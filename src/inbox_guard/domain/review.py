"""Agrupamento de e-mails para revisão manual."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from inbox_guard.domain.analyzer import EmailSummary
from inbox_guard.domain.classification import EmailCategory, classify_summary


@dataclass(frozen=True, slots=True)
class SenderKey:
    """Identidade estável de um remetente/lista dentro de uma conta."""

    account_id: str
    sender_email: str
    list_id: str | None


@dataclass(frozen=True, slots=True)
class SenderGroup:
    """Mensagens agrupadas para uma única decisão de revisão."""

    key: SenderKey
    sender_name: str
    sender_domain: str
    category: EmailCategory
    message_count: int
    subjects: tuple[str, ...]
    representative_summary: EmailSummary
    latest_message_at: datetime | None = None


def group_summaries(
    summaries: Iterable[EmailSummary],
    *,
    account_id: str,
) -> tuple[SenderGroup, ...]:
    """Agrupa resumos por conta, remetente e List-ID."""
    grouped: dict[SenderKey, list[EmailSummary]] = {}

    for summary in summaries:
        key = SenderKey(
            account_id=account_id.strip(),
            sender_email=summary.sender_email.strip().lower(),
            list_id=(
                summary.list_id.strip().lower()
                if summary.list_id
                else None
            ),
        )
        grouped.setdefault(key, []).append(summary)

    groups: list[SenderGroup] = []

    for key, group_summaries_list in grouped.items():
        representative = group_summaries_list[-1]

        groups.append(
            SenderGroup(
                key=key,
                sender_name=representative.sender_name,
                sender_domain=representative.sender_domain,
                category=_group_category(group_summaries_list),
                message_count=len(group_summaries_list),
                subjects=tuple(
                    summary.subject
                    for summary in group_summaries_list
                ),
                representative_summary=representative,
                latest_message_at=_latest_message_at(
                    group_summaries_list
                ),
            )
        )

    return tuple(groups)


def _latest_message_at(
    summaries: list[EmailSummary],
) -> datetime | None:
    """Devolve a data da mensagem mais recente, se houver data."""
    dates = [
        summary.received_at
        for summary in summaries
        if summary.received_at is not None
    ]
    return max(dates, default=None)


def _group_category(
    summaries: list[EmailSummary],
) -> EmailCategory:
    """Escolhe a categoria mais cautelosa presente no grupo."""
    categories = {classify_summary(summary) for summary in summaries}

    if EmailCategory.SUSPICIOUS in categories:
        return EmailCategory.SUSPICIOUS

    if EmailCategory.MARKETING in categories:
        return EmailCategory.MARKETING

    return EmailCategory.TRANSACTIONAL_OR_UNKNOWN