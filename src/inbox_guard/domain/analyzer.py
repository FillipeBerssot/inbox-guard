"""Análise offline de cabeçalhos de e-mail."""

import re
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import urlparse

ANGLE_VALUE_RE = re.compile(r"<([^<>]+)>")
AUTH_RESULT_RE = re.compile(r"\b(spf|dkim|dmarc)=([a-z]+)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class AuthenticationSummary:
    spf: str | None
    dkim: str | None
    dmarc: str | None


@dataclass(frozen=True, slots=True)
class EmailSummary:
    sender_name: str
    sender_email: str
    sender_domain: str
    subject: str
    list_id: str | None
    unsubscribe_urls: tuple[str, ...]
    unsubscribe_mailtos: tuple[str, ...]
    one_click_unsubscribe: bool
    authentication: AuthenticationSummary
    warnings: tuple[str, ...]


def analyze_email_file(path: Path) -> EmailSummary:
    """Lê um arquivo .eml e devolve um resumo dos cabeçalhos."""
    with path.open("rb") as file:
        message = BytesParser(policy=policy.default).parse(file)

    sender_header = message["From"]
    sender = None
    if sender_header is not None and sender_header.addresses:
        sender = sender_header.addresses[0]

    unsubscribe_values = _extract_angle_values(
        str(message["List-Unsubscribe"] or "")
    )
    unsubscribe_urls = tuple(
        value
        for value in unsubscribe_values
        if value.lower().startswith(("https://", "http://"))
    )
    unsubscribe_mailtos = tuple(
        value
        for value in unsubscribe_values
        if value.lower().startswith("mailto:")
    )

    post_header = str(message["List-Unsubscribe-Post"] or "").strip().lower()
    one_click_unsubscribe = (
        post_header == "list-unsubscribe=one-click" and bool(unsubscribe_urls)
    )

    authentication = _parse_authentication_results(
        [str(value) for value in message.get_all("Authentication-Results", [])])

    sender_domain = sender.domain if sender else ""
    warnings = _build_warnings(
        sender_domain=sender_domain,
        unsubscribe_urls=unsubscribe_urls,
        authentication=authentication,
    )

    return EmailSummary(
        sender_name=sender.display_name if sender else "",
        sender_email=sender.addr_spec if sender else "",
        sender_domain=sender_domain,
        subject=str(message["Subject"] or ""),
        list_id=_extract_list_id(str(message["List-ID"] or "")),
        unsubscribe_urls=unsubscribe_urls,
        unsubscribe_mailtos=unsubscribe_mailtos,
        one_click_unsubscribe=one_click_unsubscribe,
        authentication=authentication,
        warnings=warnings,
    )


def _extract_angle_values(header_value: str) -> tuple[str, ...]:
    return tuple(
        value.strip() for value in ANGLE_VALUE_RE.findall(header_value)
    )


def _extract_list_id(header_value: str) -> str | None:
    values = _extract_angle_values(header_value)
    return values[0] if values else None


def _parse_authentication_results(
    header_values: list[str],
) -> AuthenticationSummary:
    results: dict[str, str] = {}

    for header_value in header_values:
        for method, result in AUTH_RESULT_RE.findall(header_value):
            results.setdefault(method.lower(), result.lower())

    return AuthenticationSummary(
        spf=results.get("spf"),
        dkim=results.get("dkim"),
        dmarc=results.get("dmarc"),
    )


def _build_warnings(
    *,
    sender_domain: str,
    unsubscribe_urls: tuple[str, ...],
    authentication: AuthenticationSummary,
) -> tuple[str, ...]:
    warnings: list[str] = []

    auth_results = (
        authentication.spf,
        authentication.dkim,
        authentication.dmarc,
    )
    if "fail" in auth_results:
        warnings.append("authentication_failed")

    parsed_urls = [urlparse(url) for url in unsubscribe_urls]

    if any(parsed.scheme.lower() == "http" for parsed in parsed_urls):
        warnings.append("insecure_unsubscribe_url")

    if sender_domain and any(
        not _is_same_domain_or_subdomain(parsed.hostname or "", sender_domain)
        for parsed in parsed_urls
    ):
        warnings.append("unsubscribe_domain_mismatch")

    return tuple(warnings)


def _is_same_domain_or_subdomain(hostname: str, domain: str) -> bool:
    hostname = hostname.lower().rstrip(".")
    domain = domain.lower().rstrip(".")
    return hostname == domain or hostname.endswith(f".{domain}")