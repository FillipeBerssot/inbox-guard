"""Testes da renovação segura do token do Google."""

import pytest

from inbox_guard.integrations.google_oauth import (
    GMAIL_METADATA_SCOPE,
    GoogleOAuthConfig,
    OAuthTokens,
)
from inbox_guard.integrations.google_token_provider import (
    GoogleTokenError,
    GoogleTokenProvider,
)
from inbox_guard.storage.credential_store import StoredGoogleCredentials


class FakeCredentialStore:
    def __init__(self, credentials=None):
        self.credentials = credentials
        self.saved = []

    def load_google_credentials(self):
        return self.credentials

    def save_google_credentials(self, credentials):
        self.credentials = credentials
        self.saved.append(credentials)


class FakeOAuthClient:
    def __init__(self, refreshed_tokens):
        self.refreshed_tokens = refreshed_tokens
        self.refresh_calls = []

    def refresh_access_token(self, refresh_token):
        self.refresh_calls.append(refresh_token)
        return self.refreshed_tokens


def _credentials(*, expires_at, refresh_token="refresh-ficticio"):
    return StoredGoogleCredentials(
        config=GoogleOAuthConfig(
            client_id="cliente-ficticio",
            client_secret="segredo-ficticio",
        ),
        tokens=OAuthTokens(
            access_token="access-atual",
            refresh_token=refresh_token,
            expires_at=expires_at,
            scope=GMAIL_METADATA_SCOPE,
        ),
        account_email="fillipe@example.com",
    )


def _provider(store, oauth_client):
    return GoogleTokenProvider(
        credential_store=store,
        oauth_client_factory=lambda config: oauth_client,
        clock=lambda: 1_000,
    )


def test_token_provider_uses_valid_access_token():
    store = FakeCredentialStore(_credentials(expires_at=2_000))
    oauth_client = FakeOAuthClient(
        OAuthTokens(
            access_token="access-novo",
            refresh_token="refresh-ficticio",
            expires_at=4_600,
            scope=GMAIL_METADATA_SCOPE,
        )
    )

    token = _provider(store, oauth_client).get_access_token()

    assert token == "access-atual"
    assert oauth_client.refresh_calls == []
    assert store.saved == []


def test_token_provider_refreshes_and_saves_expired_token():
    store = FakeCredentialStore(_credentials(expires_at=1_030))
    oauth_client = FakeOAuthClient(
        OAuthTokens(
            access_token="access-novo",
            refresh_token="refresh-ficticio",
            expires_at=4_600,
            scope=GMAIL_METADATA_SCOPE,
        )
    )

    token = _provider(store, oauth_client).get_access_token()

    assert token == "access-novo"
    assert oauth_client.refresh_calls == ["refresh-ficticio"]
    assert len(store.saved) == 1
    assert store.saved[0].tokens.access_token == "access-novo"
    assert store.saved[0].account_email == "fillipe@example.com"


def test_token_provider_requires_connection():
    store = FakeCredentialStore()
    oauth_client = FakeOAuthClient(
        OAuthTokens(
            access_token="access-novo",
            refresh_token="refresh-ficticio",
            expires_at=4_600,
            scope=GMAIL_METADATA_SCOPE,
        )
    )

    with pytest.raises(GoogleTokenError, match="make connect-google"):
        _provider(store, oauth_client).get_access_token()


def test_token_provider_requires_refresh_token():
    store = FakeCredentialStore(
        _credentials(expires_at=900, refresh_token=None)
    )
    oauth_client = FakeOAuthClient(
        OAuthTokens(
            access_token="access-novo",
            refresh_token=None,
            expires_at=4_600,
            scope=GMAIL_METADATA_SCOPE,
        )
    )

    with pytest.raises(GoogleTokenError, match="reconectar"):
        _provider(store, oauth_client).get_access_token()