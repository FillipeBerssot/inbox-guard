"""Sincronização de metadados recentes do Gmail."""

import time
from collections.abc import Callable
from typing import Protocol

from inbox_guard.domain.review import SenderGroup, group_summaries
from inbox_guard.integrations.gmail import (
    GmailClient,
    GmailMessage,
    UrllibGmailTransport,
)
from inbox_guard.integrations.google_token_provider import GoogleTokenProvider

SECONDS_PER_DAY = 86_400


class TokenProvider(Protocol):
    def get_access_token(self) -> str:
        ...


class GmailMetadataClient(Protocol):
    def fetch_recent_messages(
        self,
        *,
        limit: int,
        since_ms: int,
        page_size: int,
    ) -> tuple[GmailMessage, ...]:
        ...


def _default_gmail_client_factory(
    access_token_provider: Callable[[], str],
) -> GmailMetadataClient:
    return GmailClient(
        transport=UrllibGmailTransport(),
        access_token_provider=access_token_provider,
    )


def fetch_gmail_groups(
    *,
    token_provider: TokenProvider | None = None,
    gmail_client_factory: Callable[
        [Callable[[], str]],
        GmailMetadataClient,
    ] = _default_gmail_client_factory,
    clock: Callable[[], float] = time.time,
    days: int = 30,
    limit: int = 200,
) -> tuple[SenderGroup, ...]:
    """Busca metadados recentes e agrupa remetentes para revisão."""
    if days < 1:
        raise ValueError("O período deve ser de pelo menos 1 dias.")
    if limit < 1:
        raise ValueError("O limite deve ser de pelo menos 1 mensagem.")

    provider = token_provider or GoogleTokenProvider()
    gmail_client = gmail_client_factory(provider.get_access_token)
    since_ms = (int(clock()) - days * SECONDS_PER_DAY) * 1_000
    messages = gmail_client.fetch_recent_messages(
        limit=limit,
        since_ms=since_ms,
        page_size=min(100, limit),
    )
    ordered_messages = sorted(
        messages,
        key=lambda message: message.internal_date_ms,
    )
    summaries = [message.summary for message in ordered_messages]
    return group_summaries(summaries, account_id="gmail")