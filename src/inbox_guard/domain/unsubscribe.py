"""Plano seguro de descadastro para um grupo de remetentes."""

from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import urlsplit

from inbox_guard.domain.classification import EmailCategory
from inbox_guard.domain.review import SenderGroup


class UnsubscribeMethod(StrEnum):
    """Método possível para descadastrar um grupo."""

    ONE_CLICK_POST = "one_click_post"
    MANUAL_WEB = "manual_web"
    MANUAL_MAILTO = "manual_mailto"
    BLOCKED_SUSPICIOUS = "blocked_suspicious"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class UnsubscribePlan:
    """Método escolhido, destino e motivo da escolha."""

    method: UnsubscribeMethod
    target: str | None = field(repr=False)
    reason: str


def plan_unsubscribe(group: SenderGroup) -> UnsubscribePlan:
    """Escolhe o método sem acessar rede nem executar descadastro."""
    summary = group.representative_summary
    warnings = set(summary.warnings)
    domain_mismatch = (
        "unsubscribe_domain_mismatch" in warnings
    )
    serious_warnings = warnings - {
        "unsubscribe_domain_mismatch"
    }

    if serious_warnings or (
        group.category is EmailCategory.SUSPICIOUS
        and not domain_mismatch
    ):
        return UnsubscribePlan(
            method=UnsubscribeMethod.BLOCKED_SUSPICIOUS,
            target=None,
            reason="suspicious_sender",
        )

    if domain_mismatch and summary.authentication.dmarc != "pass":
        return UnsubscribePlan(
            method=UnsubscribeMethod.BLOCKED_SUSPICIOUS,
            target=None,
            reason="suspicious_sender",
        )

    safe_url = _first_safe_https_url(
        summary.unsubscribe_urls,
        sender_domain=summary.sender_domain,
        allow_other_domain=domain_mismatch,
    )
    if safe_url is not None:
        if summary.one_click_unsubscribe:
            return UnsubscribePlan(
                method=UnsubscribeMethod.ONE_CLICK_POST,
                target=safe_url,
                reason="one_click_available",
            )
        return UnsubscribePlan(
            method=UnsubscribeMethod.MANUAL_WEB,
            target=safe_url,
            reason="manual_web_required",
        )

    if summary.unsubscribe_urls:
        return UnsubscribePlan(
            method=UnsubscribeMethod.BLOCKED_SUSPICIOUS,
            target=None,
            reason="unsafe_unsubscribe_url",
        )

    mailto = _first_mailto(summary.unsubscribe_mailtos)
    if mailto is not None:
        return UnsubscribePlan(
            method=UnsubscribeMethod.MANUAL_MAILTO,
            target=mailto,
            reason="manual_mailto_required",
        )

    return UnsubscribePlan(
        method=UnsubscribeMethod.UNAVAILABLE,
        target=None,
        reason="no_unsubscribe_mechanism",
    )


def _first_safe_https_url(
    urls: tuple[str, ...],
    *,
    sender_domain: str,
    allow_other_domain: bool = False,
) -> str | None:
    for url in urls:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").lower()
        if parsed.scheme.lower() != "https":
            continue
        if not hostname or parsed.username or parsed.password:
            continue
        if allow_other_domain or _is_same_domain_or_subdomain(
            hostname,
            sender_domain,
        ):
            return url
    return None


def _first_mailto(mailtos: tuple[str, ...]) -> str | None:
    for mailto in mailtos:
        if mailto.lower().startswith("mailto:") and "@" in mailto:
            return mailto
    return None


def _is_same_domain_or_subdomain(
    hostname: str,
    domain: str,
) -> bool:
    normalized_domain = domain.strip().lower()
    return bool(normalized_domain) and (
        hostname == normalized_domain
        or hostname.endswith(f".{normalized_domain}")
    )