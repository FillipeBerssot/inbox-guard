from datetime import UTC, datetime, timedelta

from inbox_guard.domain.monitoring import (
    UnsubscribeMonitoringStatus,
    evaluate_unsubscribe_monitoring,
)

EXECUTED_AT = datetime(2026, 12, 21, 12, tzinfo=UTC)


def test_monitoring_waits_during_grace_period() -> None:
    status = evaluate_unsubscribe_monitoring(
        latest_message_at=EXECUTED_AT + timedelta(days=3),
        executed_at=EXECUTED_AT,
        now=EXECUTED_AT + timedelta(days=3),
    )

    assert status is UnsubscribeMonitoringStatus.WAITING


def test_monitoring_detects_return_after_grace_period() -> None:
    status = evaluate_unsubscribe_monitoring(
        latest_message_at=EXECUTED_AT + timedelta(days=7, seconds=1),
        executed_at=EXECUTED_AT,
        now=EXECUTED_AT + timedelta(days=8),
    )

    assert status is UnsubscribeMonitoringStatus.RETURNED


def test_monitoring_reports_no_return_after_grace_period() -> None:
    status = evaluate_unsubscribe_monitoring(
        latest_message_at=EXECUTED_AT - timedelta(days=1),
        executed_at=EXECUTED_AT,
        now=EXECUTED_AT + timedelta(days=8),
    )

    assert status is UnsubscribeMonitoringStatus.NO_RETURN_DETECTED


def test_monitoring_handles_group_without_message_date() -> None:
    status = evaluate_unsubscribe_monitoring(
        latest_message_at=None,
        executed_at=EXECUTED_AT,
        now=EXECUTED_AT + timedelta(days=8),
    )

    assert status is UnsubscribeMonitoringStatus.NO_RETURN_DETECTED