from dataclasses import replace
from pathlib import Path

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.domain.classification import EmailCategory
from inbox_guard.domain.review import SenderKey, group_summaries

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def test_groups_summaries_by_account_sender_and_list() -> None:
    marketing = analyze_email_file(FIXTURES_DIR / "marketing_one_click.eml")
    transactional = analyze_email_file(
        FIXTURES_DIR / "transactional_no_unsubscribe.eml"
    )
    suspicious = analyze_email_file(
        FIXTURES_DIR / "suspicious_marketing.eml"
    )

    groups = group_summaries(
        [marketing, marketing, transactional, suspicious],
        account_id="offline",
    )

    assert len(groups) == 2

    offers_group = groups[0]
    assert offers_group.key == SenderKey(
        account_id="offline",
        sender_email="ofertas@loja.example",
        list_id="ofertas.loja.example",
    )
    assert offers_group.message_count == 3
    assert offers_group.category is EmailCategory.SUSPICIOUS
    assert offers_group.subjects == (
        "Ofertas da semana",
        "Ofertas da semana",
        "Oferta imperdível, confirme agora",
    )
    assert offers_group.representative_summary == suspicious

    orders_group = groups[1]
    assert orders_group.key.sender_email == "pedidos@loja.example"
    assert orders_group.key.list_id is None
    assert orders_group.message_count == 1
    assert (
        orders_group.category
        is EmailCategory.TRANSACTIONAL_OR_UNKNOWN
    )


def test_grouping_ignores_sender_and_list_case() -> None:
    marketing = analyze_email_file(FIXTURES_DIR / "marketing_one_click.eml")
    uppercase = replace(
        marketing,
        sender_email="OFERTAS@LOJA.EXAMPLE",
        list_id="OFERTAS.LOJA.EXAMPLE",
    )

    groups = group_summaries(
        [marketing, uppercase],
        account_id="offline",
    )

    assert len(groups) == 1
    assert groups[0].message_count == 2
    assert groups[0].key.sender_email == "ofertas@loja.example"
    assert groups[0].key.list_id == "ofertas.loja.example"