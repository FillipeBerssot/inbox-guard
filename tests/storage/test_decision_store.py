import stat
from pathlib import Path

from inbox_guard.domain.review import SenderKey
from inbox_guard.storage.decision_store import DecisionStore, ReviewDecision


def make_key(
    *,
    account_id: str = "offline",
    sender_email: str = "ofertas@loja.example",
    list_id: str | None = "ofertas.loja.example",
) -> SenderKey:
    return SenderKey(
        account_id=account_id,
        sender_email=sender_email,
        list_id=list_id,
    )


def test_decision_defaults_to_pending(tmp_path: Path) -> None:
    store = DecisionStore(tmp_path / "decisions.db")

    assert store.get_decision(make_key()) is ReviewDecision.PENDING


def test_decision_persists_and_can_be_updated(tmp_path: Path) -> None:
    database_path = tmp_path / "decisions.db"
    key = make_key()

    store = DecisionStore(database_path)
    store.save_decision(key, ReviewDecision.UNSUBSCRIBE)

    reopened_store = DecisionStore(database_path)
    assert reopened_store.get_decision(key) is ReviewDecision.UNSUBSCRIBE

    reopened_store.save_decision(key, ReviewDecision.KEEP)

    assert reopened_store.get_decision(key) is ReviewDecision.KEEP
    assert reopened_store.list_decisions() == {key: ReviewDecision.KEEP}


def test_decisions_are_separate_by_account_and_list(
    tmp_path: Path,
) -> None:
    store = DecisionStore(tmp_path / "decisions.db")

    offers_key = make_key()
    orders_key = make_key(
        sender_email="pedidos@loja.example",
        list_id=None,
    )
    other_account_key = make_key(account_id="gmail")

    store.save_decision(offers_key, ReviewDecision.UNSUBSCRIBE)
    store.save_decision(orders_key, ReviewDecision.KEEP)

    assert store.get_decision(offers_key) is ReviewDecision.UNSUBSCRIBE
    assert store.get_decision(orders_key) is ReviewDecision.KEEP
    assert store.get_decision(other_account_key) is ReviewDecision.PENDING


def test_database_file_has_restrictive_permissions(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "decisions.db"

    DecisionStore(database_path)

    permissions = stat.S_IMODE(database_path.stat().st_mode)
    assert permissions == 0o600