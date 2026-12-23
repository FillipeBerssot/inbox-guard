"""Servidor local do Inbox Guard."""

import argparse
import time
from collections.abc import Callable
from pathlib import Path
from threading import Lock

import uvicorn
from fastapi import FastAPI

from inbox_guard.demo.demo_data import demo_groups
from inbox_guard.domain.review import SenderGroup
from inbox_guard.integrations.gmail import GmailApiError
from inbox_guard.integrations.gmail_sync import fetch_gmail_groups
from inbox_guard.integrations.google_token_provider import GoogleTokenError
from inbox_guard.integrations.microsoft_token_provider import (
    MicrosoftTokenError,
)
from inbox_guard.integrations.outlook import OutlookApiError
from inbox_guard.integrations.outlook_sync import fetch_outlook_groups
from inbox_guard.integrations.unsubscribe_executor import (
    OneClickTransport,
    UrllibOneClickTransport,
)
from inbox_guard.interface.web import create_app
from inbox_guard.storage.credential_store import CredentialStoreError
from inbox_guard.storage.decision_store import DecisionStore
from inbox_guard.storage.execution_store import ExecutionStore

HOST = "127.0.0.1"
PORT = 8765
DEFAULT_DATABASE_PATH = Path("data/inbox-guard-demo.db")
DEFAULT_GMAIL_DATABASE_PATH = Path("data/inbox-guard.db")
DEFAULT_REAL_DATABASE_PATH = DEFAULT_GMAIL_DATABASE_PATH
CACHE_SECONDS = 300

GroupsProvider = Callable[[], tuple[SenderGroup, ...]]


class CachedGroupsProvider:
    """Mantém os grupos em memória por alguns minutos."""

    def __init__(
        self,
        provider: GroupsProvider,
        *,
        cache_seconds: int = CACHE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._provider = provider
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._lock = Lock()
        self._groups: tuple[SenderGroup, ...] | None = None
        self._loaded_at = 0.0

    def __call__(self) -> tuple[SenderGroup, ...]:
        with self._lock:
            now = self._clock()
            if (
                self._groups is None
                or now - self._loaded_at >= self._cache_seconds
            ):
                self._groups = self._provider()
                self._loaded_at = now
            return self._groups


def create_demo_app(
    database_path: Path = DEFAULT_DATABASE_PATH,
) -> FastAPI:
    """Cria o painel usando somente dados fictícios."""
    return create_app(
        decision_store=DecisionStore(database_path),
        groups_provider=demo_groups,
    )


def _create_real_groups_app(
    database_path: Path,
    groups_provider: GroupsProvider,
    one_click_transport: OneClickTransport | None,
) -> FastAPI:
    return create_app(
        decision_store=DecisionStore(database_path),
        execution_store=ExecutionStore(database_path),
        one_click_transport=(
            one_click_transport or UrllibOneClickTransport()
        ),
        groups_provider=CachedGroupsProvider(groups_provider),
    )


def create_gmail_app(
    database_path: Path = DEFAULT_GMAIL_DATABASE_PATH,
    *,
    groups_provider: GroupsProvider = fetch_gmail_groups,
    one_click_transport: OneClickTransport | None = None,
) -> FastAPI:
    """Cria o painel com metadados reais do Gmail."""
    return _create_real_groups_app(
        database_path,
        groups_provider,
        one_click_transport,
    )


def create_real_app(
    database_path: Path = DEFAULT_REAL_DATABASE_PATH,
    *,
    gmail_groups_provider: GroupsProvider = fetch_gmail_groups,
    outlook_groups_provider: GroupsProvider = fetch_outlook_groups,
    groups_provider: GroupsProvider | None = None,
    one_click_transport: OneClickTransport | None = None,
) -> FastAPI:
    """Cria o painel com Gmail e Outlook/Hotmail na mesma fila."""
    provider = groups_provider or (
        lambda: (
            *gmail_groups_provider(),
            *outlook_groups_provider(),
        )
    )
    return _create_real_groups_app(
        database_path,
        provider,
        one_click_transport,
    )


def run_demo_server() -> None:
    """Executa a demonstração somente no endereço de loopback."""
    print(f"Inbox Guard disponível em http://{HOST}:{PORT}")
    print("Pressione Ctrl+C para encerrar.")
    uvicorn.run(
        create_demo_app(),
        host=HOST,
        port=PORT,
        log_level="info",
    )


def run_gmail_server() -> None:
    """Sincroniza o Gmail e executa o painel local."""
    groups_provider = CachedGroupsProvider(fetch_gmail_groups)
    print("Sincronizando metadados recentes do Gmail...")
    try:
        groups = groups_provider()
    except (
        CredentialStoreError,
        GmailApiError,
        GoogleTokenError,
    ) as error:
        print(f"Erro: {error}")
        return

    print(f"{len(groups)} grupos de remetentes encontrados.")
    print(f"Inbox Guard disponível em http://{HOST}:{PORT}")
    print("Pressione Ctrl+C para encerrar.")
    uvicorn.run(
        create_gmail_app(groups_provider=groups_provider),
        host=HOST,
        port=PORT,
        log_level="info",
    )


def run_real_server() -> None:
    """Sincroniza Gmail e Outlook e executa o painel local."""
    print("Sincronizando metadados recentes do Gmail...")
    try:
        gmail_groups = fetch_gmail_groups()
    except (
        CredentialStoreError,
        GmailApiError,
        GoogleTokenError,
    ) as error:
        print(f"Erro no Gmail: {error}")
        return

    print("Sincronizando metadados recentes do Outlook/Hotmail...")
    try:
        outlook_groups = fetch_outlook_groups()
    except (
        CredentialStoreError,
        MicrosoftTokenError,
        OutlookApiError,
    ) as error:
        print(f"Erro no Outlook/Hotmail: {error}")
        return

    groups = (*gmail_groups, *outlook_groups)
    print(f"Gmail: {len(gmail_groups)} grupos de remetentes.")
    print(f"Outlook/Hotmail: {len(outlook_groups)} grupos.")
    print(f"Total: {len(groups)} grupos de remetentes.")
    print(f"Inbox Guard disponível em http://{HOST}:{PORT}")
    print("Pressione Ctrl+C para encerrar.")
    uvicorn.run(
        create_real_app(groups_provider=lambda: groups),
        host=HOST,
        port=PORT,
        log_level="info",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Executa o painel local do Inbox Guard."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--gmail",
        action="store_true",
        help="usa metadados reais do Gmail em vez da demonstração",
    )
    mode.add_argument(
        "--real",
        action="store_true",
        help="usa metadados reais do Gmail e do Outlook/Hotmail",
    )
    args = parser.parse_args()

    if args.real:
        run_real_server()
    elif args.gmail:
        run_gmail_server()
    else:
        run_demo_server()


if __name__ == "__main__":
    main()