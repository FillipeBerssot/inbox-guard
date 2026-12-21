import http.client
import threading
from urllib.parse import parse_qs, urlsplit

import pytest

from inbox_guard.integrations.google_authorization import (
    GoogleAuthorizationError,
    LoopbackCallbackReceiver,
    authorize_google_account,
    parse_callback_query,
)
from inbox_guard.integrations.google_oauth import (
    GMAIL_METADATA_SCOPE,
    GoogleOAuthConfig,
    OAuthTokens,
)


class FakeOAuthClient:
    def __init__(self) -> None:
        self.authorization_args = None
        self.exchange_args = None

    def build_authorization_url(
        self,
        *,
        redirect_uri,
        state,
        code_challenge,
    ):
        self.authorization_args = {
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": code_challenge,
        }
        return "https://accounts.google.com/o/oauth2/v2/auth?ficticio=1"

    def exchange_code(
        self,
        *,
        code,
        redirect_uri,
        code_verifier,
    ):
        self.exchange_args = {
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        }
        return OAuthTokens(
            access_token="access-ficticio",
            refresh_token="refresh-ficticio",
            expires_at=4600,
            scope=GMAIL_METADATA_SCOPE,
        )


class FakeCallbackReceiver:
    redirect_uri = "http://127.0.0.1:8766/oauth/callback"

    def __init__(self) -> None:
        self.expected_state = None

    def receive_code(self, *, expected_state):
        self.expected_state = expected_state
        return "codigo-ficticio"


class FakeCredentialStore:
    def __init__(self) -> None:
        self.saved = None

    def save_google_credentials(self, credentials) -> None:
        self.saved = credentials


def test_parse_callback_query_validates_state() -> None:
    code = parse_callback_query(
        "code=codigo-ficticio&state=estado-correto",
        expected_state="estado-correto",
    )

    assert code == "codigo-ficticio"

    with pytest.raises(GoogleAuthorizationError, match="state"):
        parse_callback_query(
            "code=codigo-ficticio&state=estado-errado",
            expected_state="estado-correto",
        )


def test_parse_callback_query_rejects_google_error() -> None:
    with pytest.raises(GoogleAuthorizationError, match="access_denied"):
        parse_callback_query(
            "error=access_denied&state=estado-correto",
            expected_state="estado-correto",
        )


def test_authorize_google_account_saves_credentials() -> None:
    config = GoogleOAuthConfig(
        client_id="cliente-ficticio.apps.googleusercontent.com",
        client_secret="segredo-ficticio",
    )
    oauth_client = FakeOAuthClient()
    receiver = FakeCallbackReceiver()
    store = FakeCredentialStore()
    opened_urls = []

    credentials = authorize_google_account(
        config=config,
        oauth_client=oauth_client,
        credential_store=store,
        callback_receiver=receiver,
        browser_opener=lambda url: opened_urls.append(url) or True,
        state_factory=lambda: "estado-ficticio",
        code_verifier_factory=lambda: (
            "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        ),
    )

    assert opened_urls == [
        "https://accounts.google.com/o/oauth2/v2/auth?ficticio=1"
    ]
    assert receiver.expected_state == "estado-ficticio"
    assert oauth_client.authorization_args == {
        "redirect_uri": receiver.redirect_uri,
        "state": "estado-ficticio",
        "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
    }
    assert oauth_client.exchange_args == {
        "code": "codigo-ficticio",
        "redirect_uri": receiver.redirect_uri,
        "code_verifier": "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
    }
    assert credentials.config == config
    assert credentials.tokens.refresh_token == "refresh-ficticio"
    assert store.saved == credentials


def test_loopback_receiver_accepts_one_callback() -> None:
    receiver = LoopbackCallbackReceiver(timeout_seconds=5)
    result = {}

    def receive() -> None:
        try:
            result["code"] = receiver.receive_code(
                expected_state="estado-correto"
            )
        except Exception as error:  # pragma: no cover - diagnóstico do teste
            result["error"] = error

    thread = threading.Thread(target=receive)
    thread.start()

    parsed = urlsplit(receiver.redirect_uri)
    connection = http.client.HTTPConnection(
        parsed.hostname,
        parsed.port,
        timeout=5,
    )
    connection.request(
        "GET",
        "/oauth/callback?code=codigo-ficticio&state=estado-correto",
    )
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()

    thread.join(timeout=5)

    assert response.status == 200
    assert response.getheader("Cache-Control") == "no-store"
    assert "Autorização recebida" in body
    assert "codigo-ficticio" not in body
    assert result == {"code": "codigo-ficticio"}
    assert parse_qs(parsed.query) == {}