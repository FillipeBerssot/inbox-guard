"""Fluxo local de autorização OAuth da Microsoft."""

import webbrowser
from collections.abc import Callable
from typing import Protocol

from inbox_guard.integrations.google_oauth import (
    generate_code_verifier,
    generate_state,
)
from inbox_guard.integrations.microsoft_oauth import (
    MicrosoftOAuthClient,
    MicrosoftOAuthConfig,
)
from inbox_guard.integrations.oauth_authorization import (
    CallbackReceiver,
    OAuthAuthorizationError,
    run_oauth_authorization,
)
from inbox_guard.integrations.oauth_authorization import (
    LoopbackCallbackReceiver as _LoopbackCallbackReceiver,
)
from inbox_guard.storage.credential_store import (
    StoredMicrosoftCredentials,
)


class MicrosoftAuthorizationError(OAuthAuthorizationError):
    """Erro seguro durante a autorização local da Microsoft."""


class CredentialSaver(Protocol):
    """Contrato mínimo para salvar credenciais Microsoft autorizadas."""

    def save_microsoft_credentials(
        self,
        credentials: StoredMicrosoftCredentials,
    ) -> None:
        ...


class MicrosoftLoopbackCallbackReceiver(_LoopbackCallbackReceiver):
    """Recebe o retorno Microsoft escutando só em 127.0.0.1.

    O redirect URI usa localhost porque é esse nome que será
    registrado no aplicativo da Microsoft.
    """

    def __init__(self, *, timeout_seconds: float = 300) -> None:
        super().__init__(
            timeout_seconds=timeout_seconds,
            redirect_hostname="localhost",
            provider_name="Microsoft",
            error_type=MicrosoftAuthorizationError,
        )


def authorize_microsoft_account(
    *,
    config: MicrosoftOAuthConfig,
    oauth_client: MicrosoftOAuthClient,
    credential_store: CredentialSaver,
    callback_receiver: CallbackReceiver,
    browser_opener: Callable[[str], bool] = webbrowser.open,
    state_factory: Callable[[], str] = generate_state,
    code_verifier_factory: Callable[[], str] = generate_code_verifier,
) -> StoredMicrosoftCredentials:
    """Executa autorização no navegador e salva tokens no cofre."""
    tokens = run_oauth_authorization(
        oauth_client=oauth_client,
        callback_receiver=callback_receiver,
        browser_opener=browser_opener,
        state_factory=state_factory,
        code_verifier_factory=code_verifier_factory,
        error_type=MicrosoftAuthorizationError,
    )

    credentials = StoredMicrosoftCredentials(
        config=config,
        tokens=tokens,
        account_email=None,
    )
    credential_store.save_microsoft_credentials(credentials)
    return credentials