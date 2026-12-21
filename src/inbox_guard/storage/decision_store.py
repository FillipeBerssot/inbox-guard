"""Persistência local das decisões de revisão."""

import sqlite3
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from inbox_guard.domain.review import SenderKey


class ReviewDecision(StrEnum):
    """Decisões que o usuário pode registrar para um grupo."""

    PENDING = "pending"
    KEEP = "keep"
    UNSUBSCRIBE = "unsubscribe"
    BLOCK = "block"
    IGNORE = "ignore"


class DecisionStore:
    """Guarda decisões em um banco SQLite local."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(
            mode=0o700,
            parents=True,
            exist_ok=True,
        )
        self._initialize()

    def save_decision(
        self,
        key: SenderKey,
        decision: ReviewDecision,
    ) -> None:
        """Salva ou atualiza a decisão de um grupo."""
        account_id, sender_email, list_id = self._normalize_key(key)

        with self._connect() as connection:
            if decision is ReviewDecision.PENDING:
                connection.execute(
                    """
                    DELETE FROM sender_decisions
                    WHERE account_id = ?
                      AND sender_email = ?
                      AND list_id = ?
                    """,
                    (account_id, sender_email, list_id),
                )
                return

            connection.execute(
                """
                INSERT INTO sender_decisions (
                    account_id,
                    sender_email,
                    list_id,
                    decision,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(account_id, sender_email, list_id)
                DO UPDATE SET
                    decision = excluded.decision,
                    updated_at = excluded.updated_at
                """,
                (
                    account_id,
                    sender_email,
                    list_id,
                    decision.value,
                    datetime.now(UTC).isoformat(),
                ),
            )

    def get_decision(self, key: SenderKey) -> ReviewDecision:
        """Retorna a decisão salva ou PENDING se não houver registro."""
        account_id, sender_email, list_id = self._normalize_key(key)

        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT decision
                FROM sender_decisions
                WHERE account_id = ?
                  AND sender_email = ?
                  AND list_id = ?
                """,
                (account_id, sender_email, list_id),
            ).fetchone()

        if row is None:
            return ReviewDecision.PENDING

        return ReviewDecision(row[0])

    def list_decisions(self) -> dict[SenderKey, ReviewDecision]:
        """Lista todas as decisões registradas."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT account_id, sender_email, list_id, decision
                FROM sender_decisions
                ORDER BY account_id, sender_email, list_id
                """
            ).fetchall()

        return {
            SenderKey(
                account_id=row[0],
                sender_email=row[1],
                list_id=row[2] or None,
            ): ReviewDecision(row[3])
            for row in rows
        }

    def _initialize(self) -> None:
        """Cria a tabela e restringe as permissões do arquivo."""
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sender_decisions (
                    account_id TEXT NOT NULL,
                    sender_email TEXT NOT NULL,
                    list_id TEXT NOT NULL DEFAULT '',
                    decision TEXT NOT NULL CHECK (
                        decision IN (
                            'keep',
                            'unsubscribe',
                            'block',
                            'ignore'
                        )
                    ),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (account_id, sender_email, list_id)
                )
                """
            )

        self.database_path.chmod(0o600)

    def _connect(self) -> sqlite3.Connection:
        """Abre uma conexão com o banco local."""
        return sqlite3.connect(self.database_path)

    @staticmethod
    def _normalize_key(key: SenderKey) -> tuple[str, str, str]:
        """Normaliza a chave para gravação no SQLite."""
        account_id = key.account_id.strip()
        sender_email = key.sender_email.strip().lower()
        list_id = key.list_id.strip().lower() if key.list_id else ""

        if not account_id:
            raise ValueError("account_id não pode ser vazio")

        if not sender_email:
            raise ValueError("sender_email não pode ser vazio")

        return account_id, sender_email, list_id