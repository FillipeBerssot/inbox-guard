from dataclasses import replace
from pathlib import Path

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.domain.queue import build_review_queue
from inbox_guard.domain.review import group_summaries
from inbox_guard.storage.decision_store import ReviewDecision

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def test_review_queue_prioritizes_pending_groups() -> None:
    marketing = analyze_email_file(FIXTURES_DIR / "marketing_one_click.eml")
    other_marketing = replace(
        marketing,
        sender_name="Outra Loja Exemplo",
        sender_email="promocoes@outra.example",
        sender_domain="outra.example",
        subject="Promoções da outra loja",
        list_id="promocoes.outra.example",
    )
    transactional = analyze_email_file(
        FIXTURES_DIR / "transactional_no_unsubscribe.eml"
    )
    suspicious = replace(
        analyze_email_file(FIXTURES_DIR / "suspicious_marketing.eml"),
        sender_email="alertas@loja.example",
        list_id="alertas.loja.example",
    )

    groups = group_summaries(
        [transactional, marketing, other_marketing, suspicious],
        account_id="offline",
    )
    marketing_group = next(
        group
        for group in groups
        if group.key.sender_email == "ofertas@loja.example"
    )

    queue = build_review_queue(
        groups,
        {marketing_group.key: ReviewDecision.KEEP},
    )

    assert [item.group.key.sender_email for item in queue] == [
        "alertas@loja.example",
        "promocoes@outra.example",
        "pedidos@loja.example",
        "ofertas@loja.example",
    ]
    assert [item.decision for item in queue] == [
        ReviewDecision.PENDING,
        ReviewDecision.PENDING,
        ReviewDecision.PENDING,
        ReviewDecision.KEEP,
    ]
    assert [item.is_pending for item in queue] == [
        True,
        True,
        True,
        False,
    ]


def test_review_queue_can_be_empty() -> None:
    assert build_review_queue([], {}) == ()