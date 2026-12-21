"""Fila ordenada de grupos aguardando revisão manual."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from inbox_guard.domain.classification import EmailCategory
from inbox_guard.domain.review import SenderGroup, SenderKey
from inbox_guard.storage.decision_store import ReviewDecision


@dataclass(frozen=True, slots=True)
class ReviewItem:
    """Um grupo de remetente junto da decisão atual do usuário."""

    group: SenderGroup
    decision: ReviewDecision

    @property
    def is_pending(self) -> bool:
        """Indica se o grupo ainda aguarda decisão."""
        return self.decision is ReviewDecision.PENDING


def build_review_queue(
    groups: Iterable[SenderGroup],
    decisions: Mapping[SenderKey, ReviewDecision],
) -> tuple[ReviewItem, ...]:
    """Monta a fila com pendências mais importantes primeiro."""
    items = [
        ReviewItem(
            group=group,
            decision=decisions.get(group.key, ReviewDecision.PENDING),
        )
        for group in groups
    ]

    return tuple(sorted(items, key=_queue_sort_key))


def _queue_sort_key(
    item: ReviewItem,
) -> tuple[int, int, int, str, str, str]:
    """Define a prioridade de exibição de um item da fila."""
    category_priority = {
        EmailCategory.SUSPICIOUS: 0,
        EmailCategory.MARKETING: 1,
        EmailCategory.TRANSACTIONAL_OR_UNKNOWN: 2,
    }

    return (
        0 if item.is_pending else 1,
        category_priority[item.group.category],
        -item.group.message_count,
        item.group.key.sender_email,
        item.group.key.list_id or "",
        item.group.key.account_id,
    )