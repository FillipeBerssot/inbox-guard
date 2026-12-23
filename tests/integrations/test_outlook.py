"""Testes do adaptador offline do Outlook/Hotmail."""

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from io import BytesIO
from typing import Any
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from inbox_guard.integrations.outlook import (
    OutlookApiError,
    OutlookClient,
    UrllibOutlookTransport,
    parse_outlook_message,
)


def test_parse_outlook_message_metadata() -> None:
    message = parse_outlook_message(
        {
            "id": "mensagem-outlook-1",
            "conversationId": "conversa-1",
            "receivedDateTime": "2026-12-23T14:30:00Z",
            "internetMessageHeaders": [
                {
                    "name": "From",
                    "value": "Loja Exemplo <ofertas@loja.example>",
                },
                {
                    "name": "Subject",
                    "value": "Ofertas da semana",
                },
                {
                    "name": "List-ID",
                    "value": "Ofertas <ofertas.loja.example>",
                },
                {
                    "name": "List-Unsubscribe",
                    "value": (
                        "<https://loja.example/descadastrar?token=segredo>, "
                        "<mailto:descadastrar@loja.example>"
                    ),
                },
                {
                    "name": "List-Unsubscribe-Post",
                    "value": "List-Unsubscribe=One-Click",
                },
                {
                    "name": "Authentication-Results",
                    "value": (
                        "mx.example; spf=pass; dkim=pass; dmarc=pass"
                    ),
                },
            ],
        }
    )

    assert message.message_id == "mensagem-outlook-1"
    assert message.conversation_id == "conversa-1"
    assert message.received_at == datetime(
        2026,
        12,
        23,
        14,
        30,
        tzinfo=UTC,
    )
    assert message.summary.sender_name == "Loja Exemplo"
    assert message.summary.sender_email == "ofertas@loja.example"
    assert message.summary.sender_domain == "loja.example"
    assert message.summary.subject == "Ofertas da semana"
    assert message.summary.list_id == "ofertas.loja.example"
    assert message.summary.unsubscribe_urls == (
        "https://loja.example/descadastrar?token=segredo",
    )
    assert message.summary.unsubscribe_mailtos == (
        "mailto:descadastrar@loja.example",
    )
    assert message.summary.one_click_unsubscribe is True
    assert message.summary.authentication.dmarc == "pass"
    assert message.summary.received_at == message.received_at
    assert message.summary.warnings == ()

class FakeOutlookTransport:
    def __init__(
        self,
        pages: list[Mapping[str, Any]],
    ) -> None:
        self.pages = pages
        self.calls: list[
            tuple[str, dict[str, str], dict[str, str]]
        ] = []

    def get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        self.calls.append((url, dict(params), dict(headers)))
        return self.pages.pop(0)


def _payload(message_id: str, received_at: str) -> dict[str, Any]:
    return {
        "id": message_id,
        "conversationId": f"conversa-{message_id}",
        "receivedDateTime": received_at,
        "internetMessageHeaders": [
            {
                "name": "From",
                "value": "Loja Exemplo <ofertas@loja.example>",
            },
            {
                "name": "Subject",
                "value": f"Mensagem {message_id}",
            },
        ],
    }


def test_outlook_client_fetches_inbox_pages() -> None:
    next_link = (
        "https://graph.microsoft.com/v1.0/me/mailFolders/"
        "inbox/messages?$skiptoken=abc"
    )
    transport = FakeOutlookTransport(
        [
            {
                "value": [
                    _payload(
                        "mensagem-2",
                        "2026-12-23T14:30:00Z",
                    )
                ],
                "@odata.nextLink": next_link,
            },
            {
                "value": [
                    _payload(
                        "mensagem-1",
                        "2026-12-22T14:30:00Z",
                    )
                ]
            },
        ]
    )
    client = OutlookClient(transport)

    messages = client.fetch_recent_messages(
        "token-secreto",
        limit=2,
        since=datetime(2026, 11, 23, 14, 30, tzinfo=UTC),
    )

    assert [message.message_id for message in messages] == [
        "mensagem-2",
        "mensagem-1",
    ]
    assert transport.calls[0][0] == (
        "https://graph.microsoft.com/v1.0/me/mailFolders/"
        "inbox/messages"
    )
    assert transport.calls[0][1] == {
        "$select": (
            "id,conversationId,receivedDateTime,"
            "internetMessageHeaders"
        ),
        "$filter": (
            "receivedDateTime ge 2026-11-23T14:30:00Z"
        ),
        "$orderby": "receivedDateTime desc",
        "$top": "2",
    }
    assert transport.calls[0][2] == {
        "Authorization": "Bearer token-secreto",
        "Accept": "application/json",
    }
    assert transport.calls[1] == (
        next_link,
        {},
        {
            "Authorization": "Bearer token-secreto",
            "Accept": "application/json",
        },
    )


def test_outlook_client_rejects_foreign_next_link() -> None:
    transport = FakeOutlookTransport(
        [
            {
                "value": [
                    _payload(
                        "mensagem-1",
                        "2026-12-23T14:30:00Z",
                    )
                ],
                "@odata.nextLink": (
                    "https://exemplo-malicioso.example/roubar-token"
                ),
            }
        ]
    )
    client = OutlookClient(transport)

    with pytest.raises(OutlookApiError):
        client.fetch_recent_messages(
            "token-secreto",
            limit=2,
            since=datetime(2026, 11, 23, 14, 30, tzinfo=UTC),
        )

    assert len(transport.calls) == 1

class FakeHttpResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = BytesIO(payload)

    def __enter__(self) -> "FakeHttpResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self._payload.read(size)


def test_urllib_outlook_transport_gets_json() -> None:
    captured: dict[str, Any] = {}

    def fake_opener(request: Any, timeout: float) -> FakeHttpResponse:
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeHttpResponse(
            json.dumps({"value": []}).encode("utf-8")
        )

    transport = UrllibOutlookTransport(
        opener=fake_opener,
        timeout_seconds=7,
    )

    result = transport.get_json(
        (
            "https://graph.microsoft.com/v1.0/me/mailFolders/"
            "inbox/messages"
        ),
        params={"$top": "2", "$select": "id,subject"},
        headers={"Authorization": "Bearer token-secreto"},
    )

    request = captured["request"]
    parsed_url = urlsplit(request.full_url)

    assert result == {"value": []}
    assert captured["timeout"] == 7
    assert request.get_method() == "GET"
    assert parsed_url.scheme == "https"
    assert parsed_url.netloc == "graph.microsoft.com"
    assert parse_qs(parsed_url.query) == {
        "$top": ["2"],
        "$select": ["id,subject"],
    }
    assert "token-secreto" not in request.full_url
    assert request.headers["Authorization"] == (
        "Bearer token-secreto"
    )
    assert request.headers["Accept"] == "application/json"
    assert request.headers["User-agent"] == "InboxGuard/0.1"


def test_urllib_outlook_transport_rejects_foreign_url() -> None:
    def fake_opener(request: Any, timeout: float) -> FakeHttpResponse:
        raise AssertionError("não deveria chamar a rede")

    transport = UrllibOutlookTransport(opener=fake_opener)

    with pytest.raises(OutlookApiError):
        transport.get_json(
            "https://exemplo-malicioso.example/messages",
            params={},
            headers={"Authorization": "Bearer token-secreto"},
        )


def test_urllib_outlook_transport_hides_http_error_body() -> None:
    def fake_opener(request: Any, timeout: float) -> FakeHttpResponse:
        raise HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            hdrs=None,
            fp=BytesIO(b"token-secreto vazou aqui"),
        )

    transport = UrllibOutlookTransport(opener=fake_opener)

    with pytest.raises(OutlookApiError) as error:
        transport.get_json(
            (
                "https://graph.microsoft.com/v1.0/me/mailFolders/"
                "inbox/messages"
            ),
            params={},
            headers={"Authorization": "Bearer token-secreto"},
        )

    assert error.value.status_code == 401
    assert "token-secreto" not in str(error.value)


def test_urllib_outlook_transport_limits_response_size() -> None:
    def fake_opener(request: Any, timeout: float) -> FakeHttpResponse:
        return FakeHttpResponse(b'{"value": ["resposta grande"]}')

    transport = UrllibOutlookTransport(
        opener=fake_opener,
        max_response_bytes=10,
    )

    with pytest.raises(OutlookApiError):
        transport.get_json(
            (
                "https://graph.microsoft.com/v1.0/me/mailFolders/"
                "inbox/messages"
            ),
            params={},
            headers={"Authorization": "Bearer token-secreto"},
        )