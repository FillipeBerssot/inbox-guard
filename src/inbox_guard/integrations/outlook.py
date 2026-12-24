"""Adaptador para respostas da Microsoft Graph do Outlook/Hotmail."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from inbox_guard.domain.analyzer import EmailSummary, analyze_headers


@dataclass(frozen=True, slots=True)
class OutlookMessage:
    """Mensagem do Outlook já convertida para o formato do projeto."""

    message_id: str
    conversation_id: str
    received_at: datetime
    summary: EmailSummary

OUTLOOK_INBOX_URL = (
    "https://graph.microsoft.com/v1.0/me/mailFolders/"
    "inbox/messages"
)

OUTLOOK_SELECT_FIELDS = (
    "id,conversationId,receivedDateTime,"
    "internetMessageHeaders"
)

OUTLOOK_INBOX_PATHS = {
    "/v1.0/me/mailFolders/inbox/messages",
    "/v1.0/me/mailFolders('inbox')/messages",
}


class OutlookApiError(RuntimeError):
    """Erro seguro ao falar com a Microsoft Graph."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code


class OutlookTransport(Protocol):
    """Contrato mínimo para fazer GET JSON na Microsoft Graph."""

    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...


class UrllibOutlookTransport:
    """Transporte HTTP real para a Microsoft Graph usando urllib."""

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
        params: Mapping[str, str],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        _validate_next_link(url)

        query = urlencode(params)
        if query:
            separator = "&" if "?" in url else "?"
            full_url = f"{url}{separator}{query}"
        else:
            full_url = url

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
                payload = response.read(
                    self._max_response_bytes + 1
                )
        except HTTPError as error:
            raise OutlookApiError(
                f"Microsoft Graph respondeu HTTP {error.code}.",
                status_code=error.code,
            ) from None
        except URLError:
            raise OutlookApiError(
                "Falha de rede ao falar com a Microsoft Graph."
            ) from None
        except TimeoutError:
            raise OutlookApiError(
                "Tempo esgotado ao falar com a Microsoft Graph."
            ) from None

        if len(payload) > self._max_response_bytes:
            raise OutlookApiError(
                "Microsoft Graph retornou resposta muito grande."
            )

        try:
            data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise OutlookApiError(
                "Microsoft Graph retornou JSON inválido."
            ) from None

        if not isinstance(data, dict):
            raise OutlookApiError(
                "Microsoft Graph retornou formato inesperado."
            )

        return data


class OutlookClient:
    """Cliente somente leitura da caixa de entrada do Outlook."""

    def __init__(self, transport: OutlookTransport) -> None:
        self._transport = transport

    def fetch_recent_messages(
        self,
        access_token: str,
        *,
        limit: int,
        since: datetime,
    ) -> tuple[OutlookMessage, ...]:
        """Busca metadados recentes, sem corpo das mensagens."""
        if limit <= 0:
            raise ValueError("O limite deve ser positivo.")

        if since.tzinfo is None:
            since = since.replace(tzinfo=UTC)

        since_utc = since.astimezone(UTC)
        since_text = since_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

        url = OUTLOOK_INBOX_URL
        params: Mapping[str, str] = {
            "$select": OUTLOOK_SELECT_FIELDS,
            "$filter": f"receivedDateTime ge {since_text}",
            "$orderby": "receivedDateTime desc",
            "$top": str(min(limit, 50)),
        }
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }

        messages: list[OutlookMessage] = []
        visited_urls: set[str] = set()

        while len(messages) < limit:
            if url in visited_urls:
                raise OutlookApiError(
                    "Paginação do Outlook repetida."
                )
            visited_urls.add(url)

            response = self._transport.get_json(
                url,
                params=params,
                headers=headers,
            )

            values = response.get("value")
            if not isinstance(values, list):
                raise OutlookApiError(
                    "Resposta do Outlook em formato inválido."
                )

            for value in values:
                if len(messages) >= limit:
                    break
                if not isinstance(value, Mapping):
                    raise OutlookApiError(
                        "Mensagem do Outlook em formato inválido."
                    )

                try:
                    messages.append(parse_outlook_message(value))
                except ValueError as error:
                    raise OutlookApiError(
                        "Mensagem do Outlook em formato inválido."
                    ) from error

            if len(messages) >= limit:
                break

            next_link = response.get("@odata.nextLink")
            if next_link is None:
                break
            if not isinstance(next_link, str):
                raise OutlookApiError(
                    "Paginação do Outlook em formato inválido."
                )

            _validate_next_link(next_link)
            url = next_link
            params = {}

        return tuple(messages)


def _validate_next_link(url: str) -> None:
    parsed = urlsplit(url)

    if (
        parsed.scheme != "https"
        or parsed.netloc != "graph.microsoft.com"
        or parsed.path not in OUTLOOK_INBOX_PATHS
    ):
        raise OutlookApiError(
            "Paginação do Outlook fora da Microsoft Graph."
        )


def parse_outlook_message(
    payload: Mapping[str, Any],
) -> OutlookMessage:
    """Converte metadados da Microsoft Graph sem ler o corpo."""
    message_id = payload.get("id")
    if not isinstance(message_id, str) or not message_id.strip():
        raise ValueError("Mensagem do Outlook sem id válido.")

    conversation_id = payload.get("conversationId")
    if not isinstance(conversation_id, str):
        conversation_id = ""

    received_at = _parse_received_at(payload.get("receivedDateTime"))
    headers = _parse_headers(payload.get("internetMessageHeaders"))

    summary = replace(
        analyze_headers(headers),
        received_at=received_at,
    )

    return OutlookMessage(
        message_id=message_id,
        conversation_id=conversation_id,
        received_at=received_at,
        summary=summary,
    )


def _parse_received_at(value: Any) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Mensagem do Outlook sem data válida.")

    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"

    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as error:
        raise ValueError(
            "Mensagem do Outlook sem data válida."
        ) from error

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)

    return parsed.astimezone(UTC)


def _parse_headers(value: Any) -> list[tuple[str, str]]:
    if value is None:
        return []

    if not isinstance(value, list):
        raise ValueError(
            "Cabeçalhos do Outlook em formato inválido."
        )

    headers: list[tuple[str, str]] = []

    for item in value:
        if not isinstance(item, Mapping):
            continue

        name = item.get("name")
        header_value = item.get("value")

        if isinstance(name, str) and isinstance(header_value, str):
            headers.append((name, header_value))

    return headers