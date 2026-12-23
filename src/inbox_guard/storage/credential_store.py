"""Armazenamento de credenciais no cofre do sistema."""

import json
from dataclasses import dataclass
from typing import Any, Protocol

from inbox_guard.integrations.google_oauth import (
    GMAIL_METADATA_SCOPE,
    GoogleOAuthConfig,
    OAuthTokens,
)
from inbox_guard.integrations.microsoft_oauth import (
    MICROSOFT_OAUTH_SCOPE,
    MicrosoftOAuthConfig,
)

SERVICE_NAME = "inbox-guard"
GOOGLE_USERNAME = "google-oauth"
MICROSOFT_USERNAME = "microsoft-oauth"

_ALLOWED_BACKEND_MODULES = {
    "keyring.backends.SecretService",
    "keyring.backends.macOS",
    "keyring.backends.Windows",
    "keyring.backends.kwallet",
}


class CredentialStoreError(RuntimeError):
    """Erro seguro ao acessar o cofre de credenciais."""


@dataclass(frozen=True, slots=True)
class StoredGoogleCredentials:
    config: GoogleOAuthConfig
    tokens: OAuthTokens
    account_email: str | None = None


@dataclass(frozen=True, slots=True)
class StoredMicrosoftCredentials:
    config: MicrosoftOAuthConfig
    tokens: OAuthTokens
    account_email: str | None = None


class KeyringBackend(Protocol):
    """Contrato mínimo de um backend de cofre do sistema."""

    def get_password(self, service: str, username: str) -> str | None:
        ...

    def set_password(
        self,
        service: str,
        username: str,
        password: str,
    ) -> None:
        ...

    def delete_password(self, service: str, username: str) -> None:
        ...


class KeyringCredentialStore:
    """Guarda credenciais OAuth no cofre do sistema."""

    def __init__(self, *, backend: KeyringBackend | None = None) -> None:
        self._backend = backend or _load_system_backend()

    def save_google_credentials(
        self,
        credentials: StoredGoogleCredentials,
    ) -> None:
        if set(credentials.tokens.scope.split()) != {GMAIL_METADATA_SCOPE}:
            raise CredentialStoreError(
                "Escopo OAuth não permitido para armazenamento."
            )

        payload = {
            "version": 1,
            "account_email": credentials.account_email,
            "config": {
                "client_id": credentials.config.client_id,
                "client_secret": credentials.config.client_secret,
            },
            "tokens": _tokens_payload(credentials.tokens),
        }
        self._save_payload(GOOGLE_USERNAME, payload)

    def load_google_credentials(self) -> StoredGoogleCredentials | None:
        payload = self._load_payload(GOOGLE_USERNAME)
        if payload is None:
            return None
        return _parse_google_credentials(payload)

    def delete_google_credentials(self) -> None:
        self._delete_payload(GOOGLE_USERNAME)

    def save_microsoft_credentials(
        self,
        credentials: StoredMicrosoftCredentials,
    ) -> None:
        if set(credentials.tokens.scope.split()) != set(
            MICROSOFT_OAUTH_SCOPE.split()
        ):
            raise CredentialStoreError(
                "Escopo OAuth não permitido para armazenamento."
            )

        payload = {
            "version": 1,
            "account_email": credentials.account_email,
            "config": {
                "client_id": credentials.config.client_id,
            },
            "tokens": _tokens_payload(credentials.tokens),
        }
        self._save_payload(MICROSOFT_USERNAME, payload)

    def load_microsoft_credentials(
        self,
    ) -> StoredMicrosoftCredentials | None:
        payload = self._load_payload(MICROSOFT_USERNAME)
        if payload is None:
            return None
        return _parse_microsoft_credentials(payload)

    def delete_microsoft_credentials(self) -> None:
        self._delete_payload(MICROSOFT_USERNAME)

    def _save_payload(
        self,
        username: str,
        payload: dict[str, Any],
    ) -> None:
        try:
            self._backend.set_password(
                SERVICE_NAME,
                username,
                json.dumps(payload, separators=(",", ":")),
            )
        except Exception:
            raise CredentialStoreError(
                "Não foi possível salvar credenciais no cofre do sistema."
            ) from None

    def _load_payload(self, username: str) -> Any | None:
        try:
            raw = self._backend.get_password(SERVICE_NAME, username)
        except Exception:
            raise CredentialStoreError(
                "Não foi possível ler credenciais do cofre do sistema."
            ) from None

        if raw is None:
            return None

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise CredentialStoreError(
                "Credenciais salvas estão corrompidas."
            ) from None

    def _delete_payload(self, username: str) -> None:
        try:
            existing = self._backend.get_password(
                SERVICE_NAME,
                username,
            )
            if existing is None:
                return
            self._backend.delete_password(SERVICE_NAME, username)
        except Exception:
            raise CredentialStoreError(
                "Não foi possível apagar credenciais do cofre do sistema."
            ) from None


def _load_system_backend() -> KeyringBackend:
    try:
        import keyring
    except ImportError:
        raise CredentialStoreError(
            "Biblioteca keyring não instalada."
        ) from None

    backend = keyring.get_keyring()
    module = type(backend).__module__

    if module not in _ALLOWED_BACKEND_MODULES:
        raise CredentialStoreError(
            "Cofre seguro do sistema não encontrado. "
            f"Backend detectado: {module}."
        )

    return backend


def _parse_google_credentials(payload: Any) -> StoredGoogleCredentials:
    config_data, tokens, account_email = _parse_common_credentials(
        payload,
        allowed_scope=GMAIL_METADATA_SCOPE,
    )

    try:
        config = GoogleOAuthConfig(
            client_id=_required_text(config_data, "client_id"),
            client_secret=_required_text(config_data, "client_secret"),
        )
    except ValueError:
        raise CredentialStoreError(
            "Credenciais salvas estão corrompidas."
        ) from None

    return StoredGoogleCredentials(
        config=config,
        tokens=tokens,
        account_email=account_email,
    )


def _parse_microsoft_credentials(
    payload: Any,
) -> StoredMicrosoftCredentials:
    config_data, tokens, account_email = _parse_common_credentials(
        payload,
        allowed_scope=MICROSOFT_OAUTH_SCOPE,
    )

    try:
        config = MicrosoftOAuthConfig(
            client_id=_required_text(config_data, "client_id"),
        )
    except ValueError:
        raise CredentialStoreError(
            "Credenciais salvas estão corrompidas."
        ) from None

    return StoredMicrosoftCredentials(
        config=config,
        tokens=tokens,
        account_email=account_email,
    )


def _parse_common_credentials(
    payload: Any,
    *,
    allowed_scope: str,
) -> tuple[dict[str, Any], OAuthTokens, str | None]:
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise CredentialStoreError("Credenciais salvas estão corrompidas.")

    config_data = payload.get("config")
    tokens_data = payload.get("tokens")
    account_email = payload.get("account_email")

    if not isinstance(config_data, dict) or not isinstance(tokens_data, dict):
        raise CredentialStoreError("Credenciais salvas estão corrompidas.")

    if account_email is not None and not isinstance(account_email, str):
        raise CredentialStoreError("Credenciais salvas estão corrompidas.")

    scope = _required_text(tokens_data, "scope")
    if set(scope.split()) != set(allowed_scope.split()):
        raise CredentialStoreError(
            "Credenciais salvas têm escopo não permitido."
        )

    expires_at = tokens_data.get("expires_at")
    if isinstance(expires_at, bool) or not isinstance(expires_at, int):
        raise CredentialStoreError("Credenciais salvas estão corrompidas.")

    refresh_token = tokens_data.get("refresh_token")
    if refresh_token is not None and not isinstance(refresh_token, str):
        raise CredentialStoreError("Credenciais salvas estão corrompidas.")

    tokens = OAuthTokens(
        access_token=_required_text(tokens_data, "access_token"),
        refresh_token=refresh_token,
        expires_at=expires_at,
        scope=scope,
        token_type=_required_text(tokens_data, "token_type"),
    )
    return config_data, tokens, account_email


def _tokens_payload(tokens: OAuthTokens) -> dict[str, Any]:
    return {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "expires_at": tokens.expires_at,
        "scope": tokens.scope,
        "token_type": tokens.token_type,
    }


def _required_text(data: dict[str, Any], field_name: str) -> str:
    value = data.get(field_name)

    if not isinstance(value, str) or not value.strip():
        raise CredentialStoreError("Credenciais salvas estão corrompidas.")

    return value.strip()