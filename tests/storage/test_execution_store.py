"""Testes da persistência dos resultados de descadastro."""

import stat
from datetime import UTC, datetime
from pathlib import Path

from inbox_guard.domain.review import SenderKey
from inbox_guard.domain.unsubscribe import UnsubscribeMethod
from inbox_guard.integrations.unsubscribe_executor import (
    ExecutionStatus,
    UnsubscribeExecutionResult,
)
from inbox_guard.storage.execution_store import ExecutionStore

KEY = SenderKey(
    account_id="gmail",
    sender_email="ofertas@loja.example",
    list_id="ofertas.loja.example",
)


def test_execution_result_persists(tmp_path: Path) -> None:
    database_path = tmp_path / "data" / "inbox-guard.db"
    executed_at = datetime(2026, 12, 21, 20, 0, tzinfo=UTC)
    store = ExecutionStore(database_path)

    store.save_execution(
        KEY,
        method=UnsubscribeMethod.ONE_CLICK_POST,
        result=UnsubscribeExecutionResult(
            status=ExecutionStatus.ACCEPTED,
            status_code=204,
            reason="request_accepted",
        ),
        executed_at=executed_at,
    )

    reopened = ExecutionStore(database_path)
    stored = reopened.get_execution(KEY)

    assert stored is not None
    assert stored.key == KEY
    assert stored.method is UnsubscribeMethod.ONE_CLICK_POST
    assert stored.result.status is ExecutionStatus.ACCEPTED
    assert stored.result.status_code == 204
    assert stored.result.reason == "request_accepted"
    assert stored.executed_at == executed_at
    assert stat.S_IMODE(database_path.stat().st_mode) == 0o600


def test_execution_result_updates_after_retry(tmp_path: Path) -> None:
    store = ExecutionStore(tmp_path / "inbox-guard.db")

    store.save_execution(
        KEY,
        method=UnsubscribeMethod.ONE_CLICK_POST,
        result=UnsubscribeExecutionResult(
            status=ExecutionStatus.FAILED,
            status_code=500,
            reason="http_error",
        ),
        executed_at=datetime(2026, 12, 21, 20, 0, tzinfo=UTC),
    )
    store.save_execution(
        KEY,
        method=UnsubscribeMethod.ONE_CLICK_POST,
        result=UnsubscribeExecutionResult(
            status=ExecutionStatus.ACCEPTED,
            status_code=200,
            reason="request_accepted",
        ),
        executed_at=datetime(2026, 12, 21, 20, 5, tzinfo=UTC),
    )

    executions = store.list_executions()

    assert list(executions) == [KEY]
    assert executions[KEY].result.status is ExecutionStatus.ACCEPTED
    assert executions[KEY].result.status_code == 200


def test_missing_execution_returns_none(tmp_path: Path) -> None:
    store = ExecutionStore(tmp_path / "inbox-guard.db")

    assert store.get_execution(KEY) is None
    assert store.list_executions() == {}