"""Fornecedor seguro de access token da Microsoft."""

import time
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from inbox_guard.integrations.google_oauth import OAuthTokens
from inbox_guard.integrations.microsoft_oauth import (
    MicrosoftOAuthClient,
    MicrosoftOAuthConfig,
    MicrosoftOAuthError,
    UrllibMicrosoftOAuthTransport,
)
from inbox_guard.storage.credential_store import (
    KeyringCredentialStore,
    StoredMicrosoftCredentials,
)

REFRESH_MARGIN_SECONDS = 60


class MicrosoftTokenError(RuntimeError):
    """Erro seguro ao obter um access token da Microsoft."""


class CredentialStore(Protocol):
    def load_microsoft_credentials(
        self,
    ) -> StoredMicrosoftCredentials | None:
        ...

    def save_microsoft_credentials(
        self,
        credentials: StoredMicrosoftCredentials,
    ) -> None:
        ...


class OAuthRefresher(Protocol):
    def refresh_access_token(self, refresh_token: str) -> OAuthTokens:
        ...


def _default_oauth_client_factory(
    config: MicrosoftOAuthConfig,
) -> OAuthRefresher:
    return MicrosoftOAuthClient(
        config=config,
        transport=UrllibMicrosoftOAuthTransport(),
    )


class MicrosoftTokenProvider:
    """Entrega um access token válido, renovando quando necessário."""

    def __init__(
        self,
        *,
        credential_store: CredentialStore | None = None,
        oauth_client_factory: Callable[
            [MicrosoftOAuthConfig],
            OAuthRefresher,
        ] = _default_oauth_client_factory,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._credential_store = credential_store or KeyringCredentialStore()
        self._oauth_client_factory = oauth_client_factory
        self._clock = clock

    def get_access_token(self) -> str:
        credentials = self._credential_store.load_microsoft_credentials()
        if credentials is None:
            raise MicrosoftTokenError(
                "Conta Microsoft não conectada. "
                "Execute make connect-microsoft."
            )

        tokens = credentials.tokens
        if tokens.expires_at > int(self._clock()) + REFRESH_MARGIN_SECONDS:
            return tokens.access_token

        if not tokens.refresh_token:
            raise MicrosoftTokenError(
                "Sessão da Microsoft expirada. É preciso reconectar "
                "com make connect-microsoft."
            )

        oauth_client = self._oauth_client_factory(credentials.config)
        try:
            refreshed_tokens = oauth_client.refresh_access_token(
                tokens.refresh_token
            )
        except MicrosoftOAuthError as error:
            status = (
                f" HTTP {error.status_code}"
                if error.status_code is not None
                else ""
            )
            raise MicrosoftTokenError(
                "Não foi possível renovar a sessão da Microsoft"
                f"{status}. É preciso reconectar "
                "com make connect-microsoft."
            ) from None

        updated_credentials = replace(
            credentials,
            tokens=refreshed_tokens,
        )
        self._credential_store.save_microsoft_credentials(
            updated_credentials
        )
        return refreshed_tokens.access_token