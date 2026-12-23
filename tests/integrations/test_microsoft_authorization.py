"""Testes offline do fluxo local de autorização da Microsoft."""

import http.client
import threading
from urllib.parse import urlsplit

from inbox_guard.integrations.google_oauth import OAuthTokens
from inbox_guard.integrations.microsoft_authorization import (
    MicrosoftLoopbackCallbackReceiver,
    authorize_microsoft_account,
)
from inbox_guard.integrations.microsoft_oauth import (
    MICROSOFT_OAUTH_SCOPE,
    MicrosoftOAuthConfig,
)


class FakeMicrosoftOAuthClient:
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
        return "https://login.microsoftonline.com/ficticio"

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
            access_token="access-microsoft-ficticio",
            refresh_token="refresh-microsoft-ficticio",
            expires_at=4600,
            scope=MICROSOFT_OAUTH_SCOPE,
        )


class FakeCallbackReceiver:
    redirect_uri = "http://localhost:8766/oauth/callback"

    def __init__(self) -> None:
        self.expected_state = None

    def receive_code(self, *, expected_state):
        self.expected_state = expected_state
        return "codigo-microsoft-ficticio"


class FakeCredentialStore:
    def __init__(self) -> None:
        self.saved = None

    def save_microsoft_credentials(self, credentials) -> None:
        self.saved = credentials


def test_authorize_microsoft_account_saves_credentials() -> None:
    config = MicrosoftOAuthConfig(
        client_id="client-id-microsoft-ficticio",
    )
    oauth_client = FakeMicrosoftOAuthClient()
    receiver = FakeCallbackReceiver()
    store = FakeCredentialStore()
    opened_urls = []

    credentials = authorize_microsoft_account(
        config=config,
        oauth_client=oauth_client,
        credential_store=store,
        callback_receiver=receiver,
        browser_opener=lambda url: opened_urls.append(url) or True,
        state_factory=lambda: "estado-microsoft-ficticio",
        code_verifier_factory=lambda: (
            "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        ),
    )

    assert opened_urls == [
        "https://login.microsoftonline.com/ficticio"
    ]
    assert receiver.expected_state == "estado-microsoft-ficticio"
    assert oauth_client.authorization_args == {
        "redirect_uri": "http://localhost:8766/oauth/callback",
        "state": "estado-microsoft-ficticio",
        "code_challenge": "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
    }
    assert oauth_client.exchange_args == {
        "code": "codigo-microsoft-ficticio",
        "redirect_uri": "http://localhost:8766/oauth/callback",
        "code_verifier": "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
    }
    assert credentials.config == config
    assert credentials.tokens.refresh_token == (
        "refresh-microsoft-ficticio"
    )
    assert store.saved == credentials


def test_microsoft_loopback_receiver_uses_localhost_redirect() -> None:
    receiver = MicrosoftLoopbackCallbackReceiver(timeout_seconds=5)
    result = {}

    def receive() -> None:
        try:
            result["code"] = receiver.receive_code(
                expected_state="estado-correto"
            )
        except Exception as error:  # pragma: no cover - diagnóstico
            result["error"] = error

    thread = threading.Thread(target=receive)
    thread.start()

    parsed = urlsplit(receiver.redirect_uri)
    assert parsed.hostname == "localhost"
    assert parsed.path == "/oauth/callback"

    connection = http.client.HTTPConnection(
        "127.0.0.1",
        parsed.port,
        timeout=5,
    )
    connection.putrequest(
        "GET",
        "/oauth/callback?code=codigo-ficticio&state=estado-correto",
        skip_host=True,
    )
    connection.putheader("Host", f"localhost:{parsed.port}")
    connection.endheaders()

    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    thread.join(timeout=5)

    assert response.status == 200
    assert response.getheader("Cache-Control") == "no-store"
    assert "Autorização recebida" in body
    assert "codigo-ficticio" not in body
    assert result == {"code": "codigo-ficticio"}