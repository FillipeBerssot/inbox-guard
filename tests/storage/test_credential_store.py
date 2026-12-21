import json

import pytest

from inbox_guard.integrations.google_oauth import (
    GMAIL_METADATA_SCOPE,
    GoogleOAuthConfig,
    OAuthTokens,
)
from inbox_guard.storage.credential_store import (
    CredentialStoreError,
    KeyringCredentialStore,
    StoredGoogleCredentials,
)


class FakeKeyringBackend:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.values.get((service, username))

    def set_password(
        self,
        service: str,
        username: str,
        password: str,
    ) -> None:
        self.values[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        del self.values[(service, username)]


def _credentials() -> StoredGoogleCredentials:
    return StoredGoogleCredentials(
        config=GoogleOAuthConfig(
            client_id="cliente-ficticio.apps.googleusercontent.com",
            client_secret="segredo-ficticio",
        ),
        tokens=OAuthTokens(
            access_token="access-ficticio",
            refresh_token="refresh-ficticio",
            expires_at=4600,
            scope=GMAIL_METADATA_SCOPE,
        ),
        account_email="fillipe@example.com",
    )


def test_credential_store_round_trip() -> None:
    backend = FakeKeyringBackend()
    store = KeyringCredentialStore(backend=backend)

    assert store.load_google_credentials() is None

    store.save_google_credentials(_credentials())
    loaded = store.load_google_credentials()

    assert loaded == _credentials()
    assert list(backend.values) == [("inbox-guard", "google-oauth")]

    raw = next(iter(backend.values.values()))
    assert json.loads(raw)["version"] == 1


def test_credential_store_delete_is_idempotent() -> None:
    backend = FakeKeyringBackend()
    store = KeyringCredentialStore(backend=backend)

    store.delete_google_credentials()
    store.save_google_credentials(_credentials())
    store.delete_google_credentials()
    store.delete_google_credentials()

    assert store.load_google_credentials() is None


def test_credential_store_rejects_corrupted_data() -> None:
    backend = FakeKeyringBackend()
    backend.values[("inbox-guard", "google-oauth")] = "não é json"
    store = KeyringCredentialStore(backend=backend)

    with pytest.raises(CredentialStoreError, match="corrompidas"):
        store.load_google_credentials()


def test_credential_store_rejects_broader_scope() -> None:
    backend = FakeKeyringBackend()
    store = KeyringCredentialStore(backend=backend)
    credentials = _credentials()
    store.save_google_credentials(credentials)

    raw = json.loads(backend.values[("inbox-guard", "google-oauth")])
    raw["tokens"]["scope"] = (
        f"{GMAIL_METADATA_SCOPE} "
        "https://www.googleapis.com/auth/gmail.readonly"
    )
    backend.values[("inbox-guard", "google-oauth")] = json.dumps(raw)

    with pytest.raises(CredentialStoreError, match="escopo"):
        store.load_google_credentials()