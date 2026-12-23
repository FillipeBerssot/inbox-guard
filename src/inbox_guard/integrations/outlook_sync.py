"""Sincronização de metadados recentes do Outlook/Hotmail."""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol

from inbox_guard.domain.review import SenderGroup, group_summaries
from inbox_guard.integrations.microsoft_token_provider import (
    MicrosoftTokenProvider,
)
from inbox_guard.integrations.outlook import (
    OutlookClient,
    OutlookMessage,
    UrllibOutlookTransport,
)


class TokenProvider(Protocol):
    def get_access_token(self) -> str:
        ...


class OutlookMetadataClient(Protocol):
    def fetch_recent_messages(
        self,
        access_token: str,
        *,
        limit: int,
        since: datetime,
    ) -> tuple[OutlookMessage, ...]:
        ...


def fetch_outlook_groups(
    *,
    token_provider: TokenProvider | None = None,
    outlook_client: OutlookMetadataClient | None = None,
    clock: Callable[[], float] = time.time,
    days: int = 30,
    limit: int = 200,
) -> tuple[SenderGroup, ...]:
    """Busca metadados recentes e agrupa remetentes para revisão."""
    if days < 1:
        raise ValueError("O período deve ser de pelo menos 1 dias.")
    if limit < 1:
        raise ValueError("O limite deve ser de pelo menos 1 mensagem.")

    provider = token_provider or MicrosoftTokenProvider()
    client = outlook_client or OutlookClient(
        transport=UrllibOutlookTransport()
    )

    now = datetime.fromtimestamp(clock(), tz=UTC)
    since = now - timedelta(days=days)
    messages = client.fetch_recent_messages(
        provider.get_access_token(),
        limit=limit,
        since=since,
    )

    ordered_messages = sorted(
        messages,
        key=lambda message: message.received_at,
    )
    summaries = [message.summary for message in ordered_messages]
    return group_summaries(summaries, account_id="outlook")