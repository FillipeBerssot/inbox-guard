"""Análise offline de cabeçalhos de e-mail."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesParser
from email.utils import parseaddr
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
    received_at: datetime | None = None


def analyze_email_file(path: Path) -> EmailSummary:
    """Lê um arquivo .eml e devolve um resumo dos cabeçalhos."""
    with path.open("rb") as file:
        message = BytesParser(policy=policy.default).parse(file)

    headers = [(name, str(value)) for name, value in message.items()]
    return analyze_headers(headers)


def analyze_headers(
    headers: Iterable[tuple[str, str]],
) -> EmailSummary:
    """Analisa cabeçalhos vindos de arquivo ou de API de e-mail."""
    normalized = _normalize_headers(headers)

    sender_name, sender_email = parseaddr(
        _first_header(normalized, "from")
    )
    sender_name = _decode_header_value(sender_name).strip()
    sender_email = sender_email.strip()
    sender_domain = _extract_domain(sender_email)

    unsubscribe_values = tuple(
        value
        for header_value in _header_values(
            normalized,
            "list-unsubscribe",
        )
        for value in _extract_angle_values(header_value)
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

    post_header = (
        _first_header(normalized, "list-unsubscribe-post")
        .strip()
        .lower()
    )
    one_click_unsubscribe = (
        post_header == "list-unsubscribe=one-click"
        and bool(unsubscribe_urls)
    )

    authentication = _parse_authentication_results(
        list(_header_values(normalized, "authentication-results"))
    )
    warnings = _build_warnings(
        sender_domain=sender_domain,
        unsubscribe_urls=unsubscribe_urls,
        authentication=authentication,
    )

    return EmailSummary(
        sender_name=sender_name,
        sender_email=sender_email,
        sender_domain=sender_domain,
        subject=_decode_header_value(
            _first_header(normalized, "subject")
        ).strip(),
        list_id=_extract_list_id(
            _first_header(normalized, "list-id")
        ),
        unsubscribe_urls=unsubscribe_urls,
        unsubscribe_mailtos=unsubscribe_mailtos,
        one_click_unsubscribe=one_click_unsubscribe,
        authentication=authentication,
        warnings=warnings,
    )


def _normalize_headers(
    headers: Iterable[tuple[str, str]],
) -> dict[str, list[str]]:
    normalized: dict[str, list[str]] = {}

    for name, value in headers:
        normalized.setdefault(name.strip().lower(), []).append(value)

    return normalized


def _header_values(
    headers: Mapping[str, list[str]],
    name: str,
) -> tuple[str, ...]:
    return tuple(headers.get(name, ()))


def _first_header(
    headers: Mapping[str, list[str]],
    name: str,
) -> str:
    values = _header_values(headers, name)
    return values[0] if values else ""


def _decode_header_value(value: str) -> str:
    try:
        return str(make_header(decode_header(value)))
    except (LookupError, UnicodeDecodeError):
        return value


def _extract_domain(email_address: str) -> str:
    if "@" not in email_address:
        return ""

    return email_address.rsplit("@", 1)[1].strip().lower().rstrip(".")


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