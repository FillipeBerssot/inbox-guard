"""Classificação inicial de e-mails para a fila de revisão."""

from enum import StrEnum

from inbox_guard.domain.analyzer import EmailSummary


class EmailCategory(StrEnum):
    """Categorias possíveis para organizar a revisão manual."""

    MARKETING = "marketing"
    TRANSACTIONAL_OR_UNKNOWN = "transactional_or_unknown"
    SUSPICIOUS = "suspicious"


def classify_summary(summary: EmailSummary) -> EmailCategory:
    """Classifica um resumo sem executar nenhuma ação."""
    warnings = set(summary.warnings)
    serious_warnings = warnings - {
        "unsubscribe_domain_mismatch"
    }

    if serious_warnings:
        return EmailCategory.SUSPICIOUS

    if (
        "unsubscribe_domain_mismatch" in warnings
        and summary.authentication.dmarc != "pass"
    ):
        return EmailCategory.SUSPICIOUS

    has_list = summary.list_id is not None
    has_unsubscribe = bool(
        summary.unsubscribe_urls or summary.unsubscribe_mailtos
    )

    if has_list or has_unsubscribe:
        return EmailCategory.MARKETING

    return EmailCategory.TRANSACTIONAL_OR_UNKNOWN