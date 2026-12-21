"""Servidor local de demonstração do Inbox Guard."""

from pathlib import Path

import uvicorn
from fastapi import FastAPI

from inbox_guard.demo.demo_data import demo_groups
from inbox_guard.interface.web import create_app
from inbox_guard.storage.decision_store import DecisionStore

HOST = "127.0.0.1"
PORT = 8765
DEFAULT_DATABASE_PATH = Path("data/inbox-guard-demo.db")


def create_demo_app(
    database_path: Path = DEFAULT_DATABASE_PATH,
) -> FastAPI:
    """Cria o painel usando somente dados fictícios."""
    return create_app(
        decision_store=DecisionStore(database_path),
        groups_provider=demo_groups,
    )


def run_demo_server() -> None:
    """Executa o painel somente no endereço de loopback."""
    print(f"Inbox Guard disponível em http://{HOST}:{PORT}")
    print("Pressione Ctrl+C para encerrar.")
    uvicorn.run(
        create_demo_app(),
        host=HOST,
        port=PORT,
        log_level="info",
    )


if __name__ == "__main__":
    run_demo_server()