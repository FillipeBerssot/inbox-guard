"""Adaptador para respostas da API do Gmail."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from inbox_guard.domain.analyzer import EmailSummary, analyze_headers


@dataclass(frozen=True, slots=True)
class GmailMessage:
    message_id: str
    thread_id: str
    label_ids: tuple[str, ...]
    internal_date_ms: int
    summary: EmailSummary


def parse_gmail_message(data: Mapping[str, Any]) -> GmailMessage:
    """Converte uma mensagem da API do Gmail em dados do projeto."""
    message_id = _required_text(data, "id")
    thread_id = _optional_text(data, "threadId")
    label_ids = _label_ids(data.get("labelIds"))
    internal_date_ms = _internal_date_ms(data.get("internalDate"))
    headers = _headers(data.get("payload"))

    return GmailMessage(
        message_id=message_id,
        thread_id=thread_id,
        label_ids=label_ids,
        internal_date_ms=internal_date_ms,
        summary=analyze_headers(headers),
    )


def _required_text(data: Mapping[str, Any], field: str) -> str:
    value = data.get(field)

    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Mensagem do Gmail sem {field}.")

    return value.strip()


def _optional_text(data: Mapping[str, Any], field: str) -> str:
    value = data.get(field)
    return value.strip() if isinstance(value, str) else ""


def _label_ids(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()

    return tuple(
        item.strip()
        for item in value
        if isinstance(item, str) and item.strip()
    )


def _internal_date_ms(value: Any) -> int:
    if isinstance(value, int):
        return value

    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0

    return 0


def _headers(payload: Any) -> list[tuple[str, str]]:
    if not isinstance(payload, Mapping):
        return []

    raw_headers = payload.get("headers")
    if not isinstance(raw_headers, list):
        return []

    headers: list[tuple[str, str]] = []

    for item in raw_headers:
        if not isinstance(item, Mapping):
            continue

        name = item.get("name")
        value = item.get("value")

        if isinstance(name, str) and isinstance(value, str):
            headers.append((name, value))

    return headers