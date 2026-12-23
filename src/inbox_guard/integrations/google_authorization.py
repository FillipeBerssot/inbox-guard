"""Fluxo local de autorização OAuth do Google."""

import webbrowser
from collections.abc import Callable
from typing import Protocol

from inbox_guard.integrations.google_oauth import (
    GoogleOAuthClient,
    GoogleOAuthConfig,
    generate_code_verifier,
    generate_state,
)
from inbox_guard.integrations.oauth_authorization import (
    CALLBACK_PATH,
    CallbackReceiver,
    OAuthAuthorizationError,
    run_oauth_authorization,
)
from inbox_guard.integrations.oauth_authorization import (
    LoopbackCallbackReceiver as _LoopbackCallbackReceiver,
)
from inbox_guard.integrations.oauth_authorization import (
    parse_callback_query as _parse_callback_query,
)
from inbox_guard.storage.credential_store import StoredGoogleCredentials

__all__ = [
    "CALLBACK_PATH",
    "CallbackReceiver",
    "CredentialSaver",
    "GoogleAuthorizationError",
    "LoopbackCallbackReceiver",
    "authorize_google_account",
    "parse_callback_query",
]


class GoogleAuthorizationError(OAuthAuthorizationError):
    """Erro seguro durante a autorização local do Google."""


class CredentialSaver(Protocol):
    """Contrato mínimo para salvar credenciais autorizadas."""

    def save_google_credentials(
        self,
        credentials: StoredGoogleCredentials,
    ) -> None:
        ...


def parse_callback_query(query: str, *, expected_state: str) -> str:
    """Valida o retorno OAuth do Google e extrai o código."""
    return _parse_callback_query(
        query,
        expected_state=expected_state,
        provider_name="Google",
        error_type=GoogleAuthorizationError,
    )


class LoopbackCallbackReceiver(_LoopbackCallbackReceiver):
    """Recebe um único retorno OAuth do Google em 127.0.0.1."""

    def __init__(self, *, timeout_seconds: float = 300) -> None:
        super().__init__(
            timeout_seconds=timeout_seconds,
            redirect_hostname="127.0.0.1",
            provider_name="Google",
            error_type=GoogleAuthorizationError,
        )


def authorize_google_account(
    *,
    config: GoogleOAuthConfig,
    oauth_client: GoogleOAuthClient,
    credential_store: CredentialSaver,
    callback_receiver: CallbackReceiver,
    browser_opener: Callable[[str], bool] = webbrowser.open,
    state_factory: Callable[[], str] = generate_state,
    code_verifier_factory: Callable[[], str] = generate_code_verifier,
) -> StoredGoogleCredentials:
    """Executa autorização no navegador e salva tokens no cofre."""
    tokens = run_oauth_authorization(
        oauth_client=oauth_client,
        callback_receiver=callback_receiver,
        browser_opener=browser_opener,
        state_factory=state_factory,
        code_verifier_factory=code_verifier_factory,
        error_type=GoogleAuthorizationError,
    )

    credentials = StoredGoogleCredentials(
        config=config,
        tokens=tokens,
        account_email=None,
    )
    credential_store.save_google_credentials(credentials)
    return credentials