"""Fornecedor seguro de access token do Google."""

import time
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from inbox_guard.integrations.google_oauth import (
    GoogleOAuthClient,
    GoogleOAuthConfig,
    GoogleOAuthError,
    OAuthTokens,
    UrllibGoogleOAuthTransport,
)
from inbox_guard.storage.credential_store import (
    KeyringCredentialStore,
    StoredGoogleCredentials,
)

REFRESH_MARGIN_SECONDS = 60


class GoogleTokenError(RuntimeError):
    """Erro seguro ao obter um access token do Google."""


class CredentialStore(Protocol):
    def load_google_credentials(self) -> StoredGoogleCredentials | None:
        ...

    def save_google_credentials(
        self,
        credentials: StoredGoogleCredentials,
    ) -> None:
        ...


class OAuthRefresher(Protocol):
    def refresh_access_token(self, refresh_token: str) -> OAuthTokens:
        ...


def _default_oauth_client_factory(
    config: GoogleOAuthConfig,
) -> OAuthRefresher:
    return GoogleOAuthClient(
        config=config,
        transport=UrllibGoogleOAuthTransport(),
    )


class GoogleTokenProvider:
    """Entrega um access token válido, renovando quando necessário."""

    def __init__(
        self,
        *,
        credential_store: CredentialStore | None = None,
        oauth_client_factory: Callable[
            [GoogleOAuthConfig],
            OAuthRefresher,
        ] = _default_oauth_client_factory,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._credential_store = credential_store or KeyringCredentialStore()
        self._oauth_client_factory = oauth_client_factory
        self._clock = clock

    def get_access_token(self) -> str:
        credentials = self._credential_store.load_google_credentials()
        if credentials is None:
            raise GoogleTokenError(
                "Conta Google não conectada. Execute make connect-google."
            )

        tokens = credentials.tokens
        if tokens.expires_at > int(self._clock()) + REFRESH_MARGIN_SECONDS:
            return tokens.access_token

        if not tokens.refresh_token:
            raise GoogleTokenError(
                "Sessão do Google expirada. É preciso reconectar "
                "com make connect-google."
            )

        oauth_client = self._oauth_client_factory(credentials.config)
        try:
            refreshed_tokens = oauth_client.refresh_access_token(
                tokens.refresh_token
            )
        except GoogleOAuthError as error:
            status = (
                f" HTTP {error.status_code}"
                if error.status_code is not None
                else ""
            )
            raise GoogleTokenError(
                "Não foi possível renovar a sessão do Google"
                f"{status}. É preciso reconectar com make connect-google."
            ) from None

        updated_credentials = replace(
            credentials,
            tokens=refreshed_tokens,
        )
        self._credential_store.save_google_credentials(updated_credentials)
        return refreshed_tokens.access_token