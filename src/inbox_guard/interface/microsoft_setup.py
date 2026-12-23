"""Comando local para conectar uma conta Microsoft ao Inbox Guard."""

from collections.abc import Callable
from typing import Any

from inbox_guard.integrations.microsoft_authorization import (
    MicrosoftAuthorizationError,
    MicrosoftLoopbackCallbackReceiver,
    authorize_microsoft_account,
)
from inbox_guard.integrations.microsoft_oauth import (
    MicrosoftOAuthClient,
    MicrosoftOAuthConfig,
    MicrosoftOAuthError,
    UrllibMicrosoftOAuthTransport,
)
from inbox_guard.storage.credential_store import (
    CredentialStoreError,
    KeyringCredentialStore,
)


def run_microsoft_setup(
    *,
    input_func: Callable[[str], str] = input,
    credential_store: Any | None = None,
    oauth_client_factory: Callable[..., Any] = MicrosoftOAuthClient,
    oauth_transport: Any | None = None,
    callback_receiver_factory: Callable[
        [],
        Any,
    ] = MicrosoftLoopbackCallbackReceiver,
    authorize_func: Callable[
        ...,
        Any,
    ] = authorize_microsoft_account,
    output_func: Callable[[str], None] = print,
) -> int:
    """Pede o Client ID e inicia a autorização da Microsoft."""
    try:
        client_id = input_func("Client ID da Microsoft: ").strip()
        if not client_id:
            output_func("Erro: informe o Client ID da Microsoft.")
            return 2

        config = MicrosoftOAuthConfig(client_id=client_id)
        store = credential_store or KeyringCredentialStore()
        transport = (
            oauth_transport or UrllibMicrosoftOAuthTransport()
        )
        oauth_client = oauth_client_factory(
            config=config,
            transport=transport,
        )
        callback_receiver = callback_receiver_factory()

        output_func(
            "Abrindo o navegador para autorizar somente "
            "a leitura básica dos metadados do Outlook/Hotmail..."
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
        MicrosoftAuthorizationError,
        MicrosoftOAuthError,
        ValueError,
    ) as error:
        output_func(f"Erro: {error}")
        return 2

    output_func(
        "Conta Microsoft conectada e credenciais salvas no cofre."
    )
    return 0


def main() -> int:
    return run_microsoft_setup()


if __name__ == "__main__":
    raise SystemExit(main())