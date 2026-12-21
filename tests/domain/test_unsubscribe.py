"""Testes do plano seguro de descadastro."""

from dataclasses import replace
from pathlib import Path

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.domain.review import group_summaries
from inbox_guard.domain.unsubscribe import (
    UnsubscribeMethod,
    plan_unsubscribe,
)

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def _group(summary):
    return group_summaries([summary], account_id="offline")[0]


def test_plan_prefers_official_one_click():
    summary = analyze_email_file(
        FIXTURES_DIR / "marketing_one_click.eml"
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.ONE_CLICK_POST
    assert plan.target == (
        "https://loja.example/unsubscribe?token=ficticio-001"
    )
    assert plan.reason == "one_click_available"


def test_plan_uses_manual_web_without_one_click():
    summary = replace(
        analyze_email_file(
            FIXTURES_DIR / "marketing_one_click.eml"
        ),
        one_click_unsubscribe=False,
        unsubscribe_mailtos=(),
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.MANUAL_WEB
    assert plan.target == (
        "https://loja.example/unsubscribe?token=ficticio-001"
    )
    assert plan.reason == "manual_web_required"


def test_plan_uses_manual_mailto_without_url():
    summary = replace(
        analyze_email_file(
            FIXTURES_DIR / "marketing_one_click.eml"
        ),
        one_click_unsubscribe=False,
        unsubscribe_urls=(),
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.MANUAL_MAILTO
    assert plan.target == (
        "mailto:unsubscribe@loja.example?subject=unsubscribe"
    )
    assert plan.reason == "manual_mailto_required"


def test_plan_blocks_suspicious_group():
    summary = analyze_email_file(
        FIXTURES_DIR / "suspicious_marketing.eml"
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.BLOCKED_SUSPICIOUS
    assert plan.target is None
    assert plan.reason == "suspicious_sender"


def test_plan_reports_unavailable_without_mechanism():
    summary = analyze_email_file(
        FIXTURES_DIR / "transactional_no_unsubscribe.eml"
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.UNAVAILABLE
    assert plan.target is None
    assert plan.reason == "no_unsubscribe_mechanism"

def test_plan_allows_authenticated_one_click_on_other_domain():
    summary = replace(
        analyze_email_file(
            FIXTURES_DIR / "marketing_one_click.eml"
        ),
        unsubscribe_urls=(
            "https://descadastro.example.net/unsubscribe"
            "?token=ficticio-001",
        ),
        warnings=("unsubscribe_domain_mismatch",),
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.ONE_CLICK_POST
    assert plan.target == (
        "https://descadastro.example.net/unsubscribe"
        "?token=ficticio-001"
    )


def test_plan_uses_manual_web_on_other_domain_without_one_click():
    summary = replace(
        analyze_email_file(
            FIXTURES_DIR / "marketing_one_click.eml"
        ),
        one_click_unsubscribe=False,
        unsubscribe_urls=(
            "https://descadastro.example.net/unsubscribe"
            "?token=ficticio-001",
        ),
        unsubscribe_mailtos=(),
        warnings=("unsubscribe_domain_mismatch",),
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.MANUAL_WEB


def test_plan_blocks_other_domain_without_dmarc_pass():
    original = analyze_email_file(
        FIXTURES_DIR / "marketing_one_click.eml"
    )
    summary = replace(
        original,
        unsubscribe_urls=(
            "https://descadastro.example.net/unsubscribe"
            "?token=ficticio-001",
        ),
        authentication=replace(
            original.authentication,
            dmarc=None,
        ),
        warnings=("unsubscribe_domain_mismatch",),
    )

    plan = plan_unsubscribe(_group(summary))

    assert plan.method is UnsubscribeMethod.BLOCKED_SUSPICIOUS
    assert plan.target is None