from dataclasses import replace
from pathlib import Path

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.domain.classification import EmailCategory, classify_summary

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def test_classifies_marketing_email() -> None:
    summary = analyze_email_file(FIXTURES_DIR / "marketing_one_click.eml")

    assert classify_summary(summary) is EmailCategory.MARKETING


def test_classifies_transactional_or_unknown_email() -> None:
    summary = analyze_email_file(
        FIXTURES_DIR / "transactional_no_unsubscribe.eml"
    )

    category = classify_summary(summary)

    assert category is EmailCategory.TRANSACTIONAL_OR_UNKNOWN


def test_classifies_suspicious_email() -> None:
    summary = analyze_email_file(FIXTURES_DIR / "suspicious_marketing.eml")

    assert classify_summary(summary) is EmailCategory.SUSPICIOUS

def test_classifies_authenticated_other_domain_as_marketing() -> None:
    summary = replace(
        analyze_email_file(FIXTURES_DIR / "marketing_one_click.eml"),
        warnings=("unsubscribe_domain_mismatch",),
    )

    assert classify_summary(summary) is EmailCategory.MARKETING


def test_classifies_other_domain_without_dmarc_as_suspicious() -> None:
    original = analyze_email_file(
        FIXTURES_DIR / "marketing_one_click.eml"
    )
    summary = replace(
        original,
        authentication=replace(
            original.authentication,
            dmarc=None,
        ),
        warnings=("unsubscribe_domain_mismatch",),
    )

    assert classify_summary(summary) is EmailCategory.SUSPICIOUS