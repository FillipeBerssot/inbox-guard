import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from inbox_guard.integrations.google_oauth import (
    GMAIL_METADATA_SCOPE,
    GoogleOAuthClient,
    GoogleOAuthConfig,
    GoogleOAuthError,
    UrllibGoogleOAuthTransport,
    code_challenge_for_verifier,
)


class FakePostTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post_form(self, url, *, data, headers):
        self.calls.append(
            {
                "url": url,
                "data": data,
                "headers": headers,
            }
        )
        return self.responses.pop(0)


def _client(transport):
    return GoogleOAuthClient(
        config=GoogleOAuthConfig(
            client_id="cliente-ficticio.apps.googleusercontent.com",
            client_secret="segredo-ficticio",
        ),
        transport=transport,
        clock=lambda: 1_000,
    )


def test_pkce_challenge_matches_rfc_example() -> None:
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"

    assert (
        code_challenge_for_verifier(verifier)
        == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


def test_authorization_url_requests_only_gmail_metadata() -> None:
    client = _client(FakePostTransport([]))

    url = client.build_authorization_url(
        redirect_uri="http://127.0.0.1:8766/oauth/callback",
        state="estado-ficticio",
        code_challenge="desafio-ficticio",
    )

    parsed = urlsplit(url)
    params = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.hostname == "accounts.google.com"
    assert params["client_id"] == [
        "cliente-ficticio.apps.googleusercontent.com"
    ]
    assert params["redirect_uri"] == [
        "http://127.0.0.1:8766/oauth/callback"
    ]
    assert params["response_type"] == ["code"]
    assert params["scope"] == [GMAIL_METADATA_SCOPE]
    assert params["access_type"] == ["offline"]
    assert params["prompt"] == ["consent"]
    assert params["state"] == ["estado-ficticio"]
    assert params["code_challenge"] == ["desafio-ficticio"]
    assert params["code_challenge_method"] == ["S256"]


def test_authorization_url_rejects_non_loopback_redirect() -> None:
    client = _client(FakePostTransport([]))

    with pytest.raises(GoogleOAuthError, match="loopback"):
        client.build_authorization_url(
            redirect_uri="https://evil.example/oauth/callback",
            state="estado-ficticio",
            code_challenge="desafio-ficticio",
        )


def test_exchange_code_returns_tokens_without_exposing_secret_in_url() -> None:
    transport = FakePostTransport(
        [
            {
                "access_token": "access-ficticio",
                "refresh_token": "refresh-ficticio",
                "expires_in": 3600,
                "scope": GMAIL_METADATA_SCOPE,
                "token_type": "Bearer",
            }
        ]
    )
    client = _client(transport)

    tokens = client.exchange_code(
        code="codigo-ficticio",
        redirect_uri="http://127.0.0.1:8766/oauth/callback",
        code_verifier="verificador-ficticio",
    )

    assert tokens.access_token == "access-ficticio"
    assert tokens.refresh_token == "refresh-ficticio"
    assert tokens.expires_at == 4600
    assert tokens.scope == GMAIL_METADATA_SCOPE

    call = transport.calls[0]
    assert call["url"] == "https://oauth2.googleapis.com/token"
    assert call["data"]["grant_type"] == "authorization_code"
    assert call["data"]["code"] == "codigo-ficticio"
    assert call["data"]["code_verifier"] == "verificador-ficticio"
    assert "segredo-ficticio" not in call["url"]


def test_refresh_preserves_refresh_token_when_google_omits_it() -> None:
    transport = FakePostTransport(
        [
            {
                "access_token": "novo-access-ficticio",
                "expires_in": 1800,
                "scope": GMAIL_METADATA_SCOPE,
                "token_type": "Bearer",
            }
        ]
    )
    client = _client(transport)

    tokens = client.refresh_access_token("refresh-antigo-ficticio")

    assert tokens.access_token == "novo-access-ficticio"
    assert tokens.refresh_token == "refresh-antigo-ficticio"
    assert tokens.expires_at == 2800
    assert transport.calls[0]["data"]["grant_type"] == "refresh_token"


def test_token_response_rejects_broader_scope() -> None:
    transport = FakePostTransport(
        [
            {
                "access_token": "access-ficticio",
                "expires_in": 3600,
                "scope": (
                    f"{GMAIL_METADATA_SCOPE} "
                    "https://www.googleapis.com/auth/gmail.readonly"
                ),
                "token_type": "Bearer",
            }
        ]
    )
    client = _client(transport)

    with pytest.raises(GoogleOAuthError, match="escopo"):
        client.refresh_access_token("refresh-ficticio")


class FakeHttpResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            return self._payload
        return self._payload[:size]


def test_urllib_oauth_transport_posts_form_without_secret_in_url() -> None:
    captured = {}

    def fake_opener(request, timeout):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["timeout"] = timeout
        captured["content_type"] = request.get_header("Content-type")
        captured["body"] = parse_qs(request.data.decode())
        return FakeHttpResponse(
            json.dumps({"access_token": "access-ficticio"}).encode()
        )

    transport = UrllibGoogleOAuthTransport(
        opener=fake_opener,
        timeout_seconds=7,
    )

    data = transport.post_form(
        "https://oauth2.googleapis.com/token",
        data={
            "client_secret": "segredo-ficticio",
            "grant_type": "refresh_token",
            "refresh_token": "refresh-ficticio",
        },
        headers={"Accept": "application/json"},
    )

    assert data == {"access_token": "access-ficticio"}
    assert captured["method"] == "POST"
    assert captured["timeout"] == 7
    assert captured["content_type"] == "application/x-www-form-urlencoded"
    assert captured["body"]["client_secret"] == ["segredo-ficticio"]
    assert captured["body"]["refresh_token"] == ["refresh-ficticio"]
    assert "segredo-ficticio" not in captured["url"]
    assert "refresh-ficticio" not in captured["url"]


def test_urllib_oauth_transport_rejects_non_google_url() -> None:
    transport = UrllibGoogleOAuthTransport(
        opener=lambda request, timeout: None
    )

    with pytest.raises(GoogleOAuthError, match="URL não permitida"):
        transport.post_form(
            "https://evil.example/token",
            data={"client_secret": "segredo-ficticio"},
            headers={},
        )


def test_urllib_oauth_transport_accepts_empty_revoke_response() -> None:
    def fake_opener(request, timeout):
        return FakeHttpResponse(b"")

    transport = UrllibGoogleOAuthTransport(opener=fake_opener)

    data = transport.post_form(
        "https://oauth2.googleapis.com/revoke",
        data={"token": "refresh-ficticio"},
        headers={},
    )

    assert data == {}


def test_urllib_oauth_transport_hides_http_error_body() -> None:
    def fake_opener(request, timeout):
        raise HTTPError(
            request.full_url,
            400,
            "Bad Request",
            hdrs=None,
            fp=io.BytesIO(b"detalhe sensivel segredo-ficticio"),
        )

    transport = UrllibGoogleOAuthTransport(opener=fake_opener)

    with pytest.raises(GoogleOAuthError) as error:
        transport.post_form(
            "https://oauth2.googleapis.com/token",
            data={"client_secret": "segredo-ficticio"},
            headers={},
        )

    assert error.value.status_code == 400
    assert "400" in str(error.value)
    assert "segredo-ficticio" not in str(error.value)
    assert "detalhe sensivel" not in str(error.value)