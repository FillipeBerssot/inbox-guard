"""Regra de monitoramento de retorno após descadastro."""

from datetime import datetime, timedelta
from enum import StrEnum


class UnsubscribeMonitoringStatus(StrEnum):
    """Estado observado após um pedido de descadastro aceito."""

    WAITING = "waiting"
    RETURNED = "returned"
    NO_RETURN_DETECTED = "no_return_detected"


def evaluate_unsubscribe_monitoring(
    *,
    latest_message_at: datetime | None,
    executed_at: datetime,
    now: datetime,
    grace_period: timedelta = timedelta(days=7),
) -> UnsubscribeMonitoringStatus:
    """Avalia se o remetente voltou depois da tolerância."""
    deadline = executed_at + grace_period

    if latest_message_at is not None and latest_message_at > deadline:
        return UnsubscribeMonitoringStatus.RETURNED

    if now <= deadline:
        return UnsubscribeMonitoringStatus.WAITING

    return UnsubscribeMonitoringStatus.NO_RETURN_DETECTED