"""Adaptador para respostas da API do Gmail."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from inbox_guard.domain.analyzer import EmailSummary, analyze_headers

GMAIL_API_BASE_URL = "https://gmail.googleapis.com/gmail/v1"

METADATA_HEADERS = (
    "From",
    "Subject",
    "Date",
    "List-ID",
    "List-Unsubscribe",
    "List-Unsubscribe-Post",
    "Authentication-Results",
)


@dataclass(frozen=True, slots=True)
class GmailMessage:
    message_id: str
    thread_id: str
    label_ids: tuple[str, ...]
    internal_date_ms: int
    summary: EmailSummary


@dataclass(frozen=True, slots=True)
class GmailMessagePage:
    message_ids: tuple[str, ...]
    next_page_token: str | None


class GmailTransport(Protocol):
    """Contrato mínimo para fazer GET JSON na API do Gmail."""

    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str | list[str]],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...


class GmailApiError(RuntimeError):
    """Erro seguro ao falar com a API do Gmail."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code


class UrllibGmailTransport:
    """Transporte HTTP real para a API do Gmail usando urllib."""

    def __init__(
        self,
        *,
        opener: Callable[..., Any] = urlopen,
        timeout_seconds: float = 15,
        max_response_bytes: int = 2_000_000,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds deve ser positivo.")
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes deve ser positivo.")

        self._opener = opener
        self._timeout_seconds = timeout_seconds
        self._max_response_bytes = max_response_bytes

    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str | list[str]],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        _validate_gmail_api_url(url)

        query = urlencode(params, doseq=True)
        full_url = f"{url}?{query}" if query else url

        request = Request(
            full_url,
            headers={
                **headers,
                "Accept": "application/json",
                "User-Agent": "InboxGuard/0.1",
            },
            method="GET",
        )

        try:
            with self._opener(
                request,
                timeout=self._timeout_seconds,
            ) as response:
                payload = response.read(self._max_response_bytes + 1)
        except HTTPError as error:
            raise GmailApiError(
                f"Gmail API respondeu HTTP {error.code}.",
                status_code=error.code,
            ) from None
        except URLError:
            raise GmailApiError(
                "Falha de rede ao falar com a Gmail API."
            ) from None
        except TimeoutError:
            raise GmailApiError(
                "Tempo esgotado ao falar com a Gmail API."
            ) from None

        if len(payload) > self._max_response_bytes:
            raise GmailApiError("Gmail API retornou resposta muito grande.")

        try:
            data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise GmailApiError(
                "Gmail API retornou JSON inválido."
            ) from None

        if not isinstance(data, dict):
            raise GmailApiError("Gmail API retornou formato inesperado.")

        return data
    

class GmailClient:
    """Cliente somente leitura de metadados do Gmail."""

    def __init__(
        self,
        *,
        transport: GmailTransport,
        access_token_provider: Callable[[], str],
    ) -> None:
        self._transport = transport
        self._access_token_provider = access_token_provider

    def list_inbox_message_ids(
        self,
        *,
        max_results: int = 100,
        page_token: str | None = None,
    ) -> GmailMessagePage:
        if max_results < 1:
            raise ValueError("max_results deve ser positivo.")

        params: dict[str, str | list[str]] = {
            "labelIds": ["INBOX"],
            "maxResults": str(min(max_results, 500)),
        }
        if page_token:
            params["pageToken"] = page_token

        data = self._get_json(
            f"{GMAIL_API_BASE_URL}/users/me/messages",
            params=params,
        )

        return GmailMessagePage(
            message_ids=_message_ids(data.get("messages")),
            next_page_token=_optional_text(data, "nextPageToken") or None,
        )

    def get_message_metadata(self, message_id: str) -> GmailMessage:
        if not message_id.strip():
            raise ValueError("message_id não pode ser vazio.")

        encoded_id = quote(message_id.strip(), safe="")
        data = self._get_json(
            f"{GMAIL_API_BASE_URL}/users/me/messages/{encoded_id}",
            params={
                "format": "metadata",
                "metadataHeaders": list(METADATA_HEADERS),
            },
        )
        return parse_gmail_message(data)

    def fetch_recent_messages(
        self,
        *,
        limit: int = 100,
        since_ms: int | None = None,
        page_size: int = 100,
    ) -> tuple[GmailMessage, ...]:
        if limit < 1:
            raise ValueError("limit deve ser positivo.")
        if page_size < 1:
            raise ValueError("page_size deve ser positivo.")

        messages: list[GmailMessage] = []
        page_token: str | None = None

        while len(messages) < limit:
            page = self.list_inbox_message_ids(
                max_results=min(page_size, limit - len(messages)),
                page_token=page_token,
            )

            if not page.message_ids:
                break

            page_has_recent_message = False

            for message_id in page.message_ids:
                message = self.get_message_metadata(message_id)

                if since_ms is not None and message.internal_date_ms < since_ms:
                    continue

                page_has_recent_message = True
                messages.append(message)

                if len(messages) >= limit:
                    break

            if since_ms is not None and not page_has_recent_message:
                break

            page_token = page.next_page_token
            if not page_token:
                break

        return tuple(messages)

    def _get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str | list[str]],
    ) -> Mapping[str, Any]:
        token = self._access_token_provider().strip()
        if not token:
            raise ValueError("Token de acesso do Gmail ausente.")

        return self._transport.get_json(
            url,
            params=params,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
        )


def parse_gmail_message(data: Mapping[str, Any]) -> GmailMessage:
    """Converte uma mensagem da API do Gmail em dados do projeto."""
    message_id = _required_text(data, "id")
    thread_id = _optional_text(data, "threadId")
    label_ids = _label_ids(data.get("labelIds"))
    internal_date_ms = _internal_date_ms(data.get("internalDate"))
    headers = _headers(data.get("payload"))
    received_at = (
        datetime.fromtimestamp(internal_date_ms / 1000, tz=UTC)
        if internal_date_ms > 0
        else None
    )
    summary = replace(
        analyze_headers(headers),
        received_at=received_at,
    )

    return GmailMessage(
        message_id=message_id,
        thread_id=thread_id,
        label_ids=label_ids,
        internal_date_ms=internal_date_ms,
        summary=summary,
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

def _message_ids(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()

    message_ids: list[str] = []

    for item in value:
        if not isinstance(item, Mapping):
            continue

        message_id = item.get("id")
        if isinstance(message_id, str) and message_id.strip():
            message_ids.append(message_id.strip())

    return tuple(message_ids)

def _validate_gmail_api_url(url: str) -> None:
    parsed = urlsplit(url)

    if (
        parsed.scheme != "https"
        or parsed.hostname != "gmail.googleapis.com"
        or not parsed.path.startswith("/gmail/v1/")
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise GmailApiError("URL não permitida para a Gmail API.")