"""Comando local para conectar uma conta Google ao Inbox Guard."""

from collections.abc import Callable
from getpass import getpass
from typing import Any

from inbox_guard.integrations.google_authorization import (
    GoogleAuthorizationError,
    LoopbackCallbackReceiver,
    authorize_google_account,
)
from inbox_guard.integrations.google_oauth import (
    GoogleOAuthClient,
    GoogleOAuthConfig,
    GoogleOAuthError,
    UrllibGoogleOAuthTransport,
)
from inbox_guard.storage.credential_store import (
    CredentialStoreError,
    KeyringCredentialStore,
)


def run_google_setup(
    *,
    input_func: Callable[[str], str] = input,
    secret_prompt: Callable[[str], str] = getpass,
    credential_store: Any | None = None,
    oauth_client_factory: Callable[..., Any] = GoogleOAuthClient,
    oauth_transport: Any | None = None,
    callback_receiver_factory: Callable[[], Any] = LoopbackCallbackReceiver,
    authorize_func: Callable[..., Any] = authorize_google_account,
    output_func: Callable[[str], None] = print,
) -> int:
    """Pede as credenciais do cliente OAuth e inicia a autorização."""
    try:
        client_id = input_func("Client ID do Google: ").strip()
        if not client_id:
            output_func("Erro: informe o Client ID do Google.")
            return 2

        client_secret = secret_prompt("Client secret do Google: ").strip()
        if not client_secret:
            output_func("Erro: informe o Client secret do Google.")
            return 2

        config = GoogleOAuthConfig(
            client_id=client_id,
            client_secret=client_secret,
        )

        store = credential_store or KeyringCredentialStore()
        transport = oauth_transport or UrllibGoogleOAuthTransport()
        oauth_client = oauth_client_factory(
            config=config,
            transport=transport,
        )
        callback_receiver = callback_receiver_factory()

        output_func(
            "Abrindo o navegador para autorizar somente "
            "os metadados do Gmail..."
        )

        authorize_func(
            config=config,
            oauth_client=oauth_client,
            credential_store=store,
            callback_receiver=callback_receiver,
        )
    except (EOFError, KeyboardInterrupt):
        output_func("Conexão cancelada.")
        return 2
    except (
        CredentialStoreError,
        GoogleAuthorizationError,
        GoogleOAuthError,
        ValueError,
    ) as error:
        output_func(f"Erro: {error}")
        return 2

    output_func("Conta Google conectada e credenciais salvas no cofre.")
    return 0


def main() -> int:
    return run_google_setup()


if __name__ == "__main__":
    raise SystemExit(main())