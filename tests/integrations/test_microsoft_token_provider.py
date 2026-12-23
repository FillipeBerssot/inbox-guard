"""Testes da renovação segura do token da Microsoft."""

import pytest

from inbox_guard.integrations.google_oauth import OAuthTokens
from inbox_guard.integrations.microsoft_oauth import (
    MICROSOFT_OAUTH_SCOPE,
    MicrosoftOAuthConfig,
)
from inbox_guard.integrations.microsoft_token_provider import (
    MicrosoftTokenError,
    MicrosoftTokenProvider,
)
from inbox_guard.storage.credential_store import (
    StoredMicrosoftCredentials,
)


class FakeCredentialStore:
    def __init__(self, credentials=None):
        self.credentials = credentials
        self.saved = []

    def load_microsoft_credentials(self):
        return self.credentials

    def save_microsoft_credentials(self, credentials):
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
    return StoredMicrosoftCredentials(
        config=MicrosoftOAuthConfig(
            client_id="cliente-microsoft-ficticio",
        ),
        tokens=OAuthTokens(
            access_token="access-atual",
            refresh_token=refresh_token,
            expires_at=expires_at,
            scope=MICROSOFT_OAUTH_SCOPE,
        ),
        account_email="fillipe@example.com",
    )


def _provider(store, oauth_client):
    return MicrosoftTokenProvider(
        credential_store=store,
        oauth_client_factory=lambda config: oauth_client,
        clock=lambda: 1_000,
    )


def _refreshed_tokens():
    return OAuthTokens(
        access_token="access-novo",
        refresh_token="refresh-novo",
        expires_at=4_600,
        scope=MICROSOFT_OAUTH_SCOPE,
    )


def test_token_provider_uses_valid_access_token():
    store = FakeCredentialStore(_credentials(expires_at=2_000))
    oauth_client = FakeOAuthClient(_refreshed_tokens())

    token = _provider(store, oauth_client).get_access_token()

    assert token == "access-atual"
    assert oauth_client.refresh_calls == []
    assert store.saved == []


def test_token_provider_refreshes_and_saves_expired_token():
    store = FakeCredentialStore(_credentials(expires_at=1_030))
    oauth_client = FakeOAuthClient(_refreshed_tokens())

    token = _provider(store, oauth_client).get_access_token()

    assert token == "access-novo"
    assert oauth_client.refresh_calls == ["refresh-ficticio"]
    assert len(store.saved) == 1
    assert store.saved[0].tokens.access_token == "access-novo"
    assert store.saved[0].tokens.refresh_token == "refresh-novo"
    assert store.saved[0].account_email == "fillipe@example.com"


def test_token_provider_requires_connection():
    store = FakeCredentialStore()
    oauth_client = FakeOAuthClient(_refreshed_tokens())

    with pytest.raises(
        MicrosoftTokenError,
        match="make connect-microsoft",
    ):
        _provider(store, oauth_client).get_access_token()


def test_token_provider_requires_refresh_token():
    store = FakeCredentialStore(
        _credentials(expires_at=900, refresh_token=None)
    )
    oauth_client = FakeOAuthClient(_refreshed_tokens())

    with pytest.raises(MicrosoftTokenError, match="reconectar"):
        _provider(store, oauth_client).get_access_token()