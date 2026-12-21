"""Persistência local dos resultados de descadastro."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from inbox_guard.domain.review import SenderKey
from inbox_guard.domain.unsubscribe import UnsubscribeMethod
from inbox_guard.integrations.unsubscribe_executor import (
    ExecutionStatus,
    UnsubscribeExecutionResult,
)


@dataclass(frozen=True, slots=True)
class StoredExecution:
    key: SenderKey
    method: UnsubscribeMethod
    result: UnsubscribeExecutionResult
    executed_at: datetime


class ExecutionStore:
    """Guarda o último resultado por remetente/lista."""

    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path
        self._database_path.parent.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )
        self._initialize()
        self._database_path.chmod(0o600)

    def save_execution(
        self,
        key: SenderKey,
        *,
        method: UnsubscribeMethod,
        result: UnsubscribeExecutionResult,
        executed_at: datetime | None = None,
    ) -> None:
        normalized = _normalize_key(key)
        when = executed_at or datetime.now(UTC)

        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO unsubscribe_executions (
                    account_id,
                    sender_email,
                    list_id,
                    method,
                    status,
                    status_code,
                    reason,
                    executed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id, sender_email, list_id)
                DO UPDATE SET
                    method = excluded.method,
                    status = excluded.status,
                    status_code = excluded.status_code,
                    reason = excluded.reason,
                    executed_at = excluded.executed_at
                """,
                (
                    normalized.account_id,
                    normalized.sender_email,
                    normalized.list_id or "",
                    method.value,
                    result.status.value,
                    result.status_code,
                    result.reason,
                    when.astimezone(UTC).isoformat(),
                ),
            )

    def get_execution(
        self,
        key: SenderKey,
    ) -> StoredExecution | None:
        normalized = _normalize_key(key)

        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT
                    account_id,
                    sender_email,
                    list_id,
                    method,
                    status,
                    status_code,
                    reason,
                    executed_at
                FROM unsubscribe_executions
                WHERE account_id = ?
                  AND sender_email = ?
                  AND list_id = ?
                """,
                (
                    normalized.account_id,
                    normalized.sender_email,
                    normalized.list_id or "",
                ),
            ).fetchone()

        return _row_to_execution(row) if row else None

    def list_executions(
        self,
    ) -> dict[SenderKey, StoredExecution]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    account_id,
                    sender_email,
                    list_id,
                    method,
                    status,
                    status_code,
                    reason,
                    executed_at
                FROM unsubscribe_executions
                ORDER BY account_id, sender_email, list_id
                """
            ).fetchall()

        executions = [_row_to_execution(row) for row in rows]
        return {execution.key: execution for execution in executions}

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._database_path)

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS unsubscribe_executions (
                    account_id TEXT NOT NULL,
                    sender_email TEXT NOT NULL,
                    list_id TEXT NOT NULL DEFAULT '',
                    method TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (
                        status IN (
                            'accepted',
                            'failed',
                            'not_executable'
                        )
                    ),
                    status_code INTEGER,
                    reason TEXT NOT NULL,
                    executed_at TEXT NOT NULL,
                    PRIMARY KEY (
                        account_id,
                        sender_email,
                        list_id
                    )
                )
                """
            )


def _normalize_key(key: SenderKey) -> SenderKey:
    account_id = key.account_id.strip()
    sender_email = key.sender_email.strip().lower()
    list_id = (
        key.list_id.strip().lower()
        if key.list_id and key.list_id.strip()
        else None
    )

    if not account_id or not sender_email:
        raise ValueError("Conta e remetente são obrigatórios.")

    return SenderKey(
        account_id=account_id,
        sender_email=sender_email,
        list_id=list_id,
    )


def _row_to_execution(
    row: tuple[object, ...],
) -> StoredExecution:
    (
        account_id,
        sender_email,
        list_id,
        method,
        status,
        status_code,
        reason,
        executed_at,
    ) = row

    return StoredExecution(
        key=SenderKey(
            account_id=str(account_id),
            sender_email=str(sender_email),
            list_id=str(list_id) or None,
        ),
        method=UnsubscribeMethod(str(method)),
        result=UnsubscribeExecutionResult(
            status=ExecutionStatus(str(status)),
            status_code=(
                int(status_code)
                if status_code is not None
                else None
            ),
            reason=str(reason),
        ),
        executed_at=datetime.fromisoformat(str(executed_at)),
    )