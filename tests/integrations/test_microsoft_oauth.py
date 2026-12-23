"""Testes offline do OAuth da Microsoft."""

import io
import json
from collections.abc import Mapping
from typing import Any
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from inbox_guard.integrations.microsoft_oauth import (
    MICROSOFT_MAIL_READ_BASIC_SCOPE,
    MICROSOFT_OAUTH_SCOPE,
    MicrosoftOAuthClient,
    MicrosoftOAuthConfig,
    MicrosoftOAuthError,
    UrllibMicrosoftOAuthTransport,
)


class FakeMicrosoftOAuthTransport:
    def __init__(self, response: Mapping[str, Any]) -> None:
        self.response = response
        self.calls: list[
            tuple[str, dict[str, str], dict[str, str]]
        ] = []

    def post_form(
        self,
        url: str,
        *,
        data: Mapping[str, str],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        self.calls.append((url, dict(data), dict(headers)))
        return self.response


def _client(
    transport: FakeMicrosoftOAuthTransport,
) -> MicrosoftOAuthClient:
    return MicrosoftOAuthClient(
        config=MicrosoftOAuthConfig(client_id="client-id-teste"),
        transport=transport,
        clock=lambda: 1_800_000_000,
    )


def test_build_microsoft_authorization_url() -> None:
    transport = FakeMicrosoftOAuthTransport({})
    client = _client(transport)

    url = client.build_authorization_url(
        redirect_uri="http://localhost:54321/oauth/callback",
        state="estado-teste",
        code_challenge="desafio-teste",
    )

    parsed = urlsplit(url)
    params = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "login.microsoftonline.com"
    assert parsed.path == "/consumers/oauth2/v2.0/authorize"
    assert params == {
        "client_id": ["client-id-teste"],
        "redirect_uri": [
            "http://localhost:54321/oauth/callback"
        ],
        "response_type": ["code"],
        "response_mode": ["query"],
        "scope": [MICROSOFT_OAUTH_SCOPE],
        "prompt": ["consent"],
        "state": ["estado-teste"],
        "code_challenge": ["desafio-teste"],
        "code_challenge_method": ["S256"],
    }
    assert set(MICROSOFT_OAUTH_SCOPE.split()) == {
        "offline_access",
        MICROSOFT_MAIL_READ_BASIC_SCOPE,
    }


def test_microsoft_authorization_rejects_non_localhost_redirect() -> None:
    client = _client(FakeMicrosoftOAuthTransport({}))

    with pytest.raises(MicrosoftOAuthError):
        client.build_authorization_url(
            redirect_uri="http://127.0.0.1:54321/oauth/callback",
            state="estado-teste",
            code_challenge="desafio-teste",
        )


def test_exchange_microsoft_code_without_client_secret() -> None:
    transport = FakeMicrosoftOAuthTransport(
        {
            "access_token": "access-token-teste",
            "refresh_token": "refresh-token-teste",
            "expires_in": 3600,
            "scope": MICROSOFT_MAIL_READ_BASIC_SCOPE,
            "token_type": "Bearer",
        }
    )
    client = _client(transport)

    tokens = client.exchange_code(
        code="codigo-teste",
        redirect_uri="http://localhost:54321/oauth/callback",
        code_verifier="verificador-teste",
    )

    assert tokens.access_token == "access-token-teste"
    assert tokens.refresh_token == "refresh-token-teste"
    assert tokens.expires_at == 1_800_003_600
    assert tokens.scope == MICROSOFT_OAUTH_SCOPE
    assert "access-token-teste" not in repr(tokens)
    assert "refresh-token-teste" not in repr(tokens)

    assert transport.calls == [
        (
            "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
            {
                "client_id": "client-id-teste",
                "code": "codigo-teste",
                "code_verifier": "verificador-teste",
                "grant_type": "authorization_code",
                "redirect_uri": (
                    "http://localhost:54321/oauth/callback"
                ),
                "scope": MICROSOFT_OAUTH_SCOPE,
            },
            {"Accept": "application/json"},
        )
    ]
    assert "client_secret" not in transport.calls[0][1]


def test_refresh_microsoft_token_uses_new_refresh_token() -> None:
    transport = FakeMicrosoftOAuthTransport(
        {
            "access_token": "novo-access-token",
            "refresh_token": "novo-refresh-token",
            "expires_in": 3600,
            "scope": MICROSOFT_OAUTH_SCOPE,
            "token_type": "Bearer",
        }
    )
    client = _client(transport)

    tokens = client.refresh_access_token("refresh-token-antigo")

    assert tokens.access_token == "novo-access-token"
    assert tokens.refresh_token == "novo-refresh-token"
    assert transport.calls[0][1] == {
        "client_id": "client-id-teste",
        "grant_type": "refresh_token",
        "refresh_token": "refresh-token-antigo",
        "scope": MICROSOFT_OAUTH_SCOPE,
    }


def test_microsoft_oauth_rejects_broader_scope() -> None:
    transport = FakeMicrosoftOAuthTransport(
        {
            "access_token": "access-token-teste",
            "refresh_token": "refresh-token-teste",
            "expires_in": 3600,
            "scope": "https://graph.microsoft.com/Mail.Read",
            "token_type": "Bearer",
        }
    )
    client = _client(transport)

    with pytest.raises(MicrosoftOAuthError):
        client.exchange_code(
            code="codigo-teste",
            redirect_uri="http://localhost:54321/oauth/callback",
            code_verifier="verificador-teste",
        )

class FakeHttpResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self) -> "FakeHttpResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self._payload[:size]


def test_microsoft_oauth_transport_posts_form_to_token_endpoint() -> None:
    captured: dict[str, Any] = {}

    def opener(request: Any, *, timeout: float) -> FakeHttpResponse:
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeHttpResponse(
            json.dumps({"access_token": "token-teste"}).encode()
        )

    transport = UrllibMicrosoftOAuthTransport(opener=opener)

    result = transport.post_form(
        "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
        data={
            "client_id": "client-id-teste",
            "code": "codigo-secreto-teste",
            "grant_type": "authorization_code",
        },
        headers={"Accept": "application/json"},
    )

    request = captured["request"]

    assert result == {"access_token": "token-teste"}
    assert captured["timeout"] == 15
    assert request.full_url == (
        "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
    )
    assert "codigo-secreto-teste" not in request.full_url
    assert parse_qs(request.data.decode()) == {
        "client_id": ["client-id-teste"],
        "code": ["codigo-secreto-teste"],
        "grant_type": ["authorization_code"],
    }
    assert request.get_header("Content-type") == (
        "application/x-www-form-urlencoded"
    )
    assert request.get_header("User-agent") == "InboxGuard/0.1"


def test_microsoft_oauth_transport_rejects_foreign_url() -> None:
    calls = 0

    def opener(request: Any, *, timeout: float) -> FakeHttpResponse:
        nonlocal calls
        calls += 1
        return FakeHttpResponse(b"{}")

    transport = UrllibMicrosoftOAuthTransport(opener=opener)

    with pytest.raises(MicrosoftOAuthError):
        transport.post_form(
            "https://example.com/token",
            data={"code": "codigo-secreto-teste"},
            headers={"Accept": "application/json"},
        )

    assert calls == 0


def test_microsoft_oauth_transport_hides_http_error_body() -> None:
    def opener(request: Any, *, timeout: float) -> FakeHttpResponse:
        raise HTTPError(
            request.full_url,
            400,
            "Bad Request",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"detalhe-secreto"}'),
        )

    transport = UrllibMicrosoftOAuthTransport(opener=opener)

    with pytest.raises(MicrosoftOAuthError) as caught:
        transport.post_form(
            "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
            data={"code": "codigo-secreto-teste"},
            headers={"Accept": "application/json"},
        )

    assert caught.value.status_code == 400
    assert "detalhe-secreto" not in str(caught.value)
    assert "codigo-secreto-teste" not in str(caught.value)