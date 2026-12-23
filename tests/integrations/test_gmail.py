import io
import json
from datetime import UTC, datetime
from urllib.error import HTTPError

import pytest

from inbox_guard.integrations.gmail import (
    METADATA_HEADERS,
    GmailApiError,
    GmailClient,
    UrllibGmailTransport,
    parse_gmail_message,
)


def test_parse_gmail_message_metadata() -> None:
    message = parse_gmail_message(
        {
            "id": "mensagem-001",
            "threadId": "conversa-001",
            "labelIds": ["INBOX", "CATEGORY_PROMOTIONS"],
            "internalDate": "1766323200000",
            "payload": {
                "headers": [
                    {
                        "name": "From",
                        "value": "Loja Exemplo <ofertas@loja.example>",
                    },
                    {"name": "Subject", "value": "Ofertas da semana"},
                    {
                        "name": "List-ID",
                        "value": "Ofertas <ofertas.loja.example>",
                    },
                    {
                        "name": "List-Unsubscribe",
                        "value": (
                            "<https://loja.example/unsubscribe"
                            "?token=ficticio>"
                        ),
                    },
                    {
                        "name": "List-Unsubscribe-Post",
                        "value": "List-Unsubscribe=One-Click",
                    },
                    {
                        "name": "Authentication-Results",
                        "value": (
                            "mx.google.com; spf=pass; "
                            "dkim=pass; dmarc=pass"
                        ),
                    },
                ]
            },
        }
    )

    assert message.message_id == "mensagem-001"
    assert message.thread_id == "conversa-001"
    assert message.label_ids == ("INBOX", "CATEGORY_PROMOTIONS")
    assert message.internal_date_ms == 1766323200000
    assert message.summary.received_at == datetime.fromtimestamp(
    1766323200,
    tz=UTC,
    )
    assert message.summary.sender_email == "ofertas@loja.example"
    assert message.summary.list_id == "ofertas.loja.example"
    assert message.summary.one_click_unsubscribe is True
    assert message.summary.warnings == ()


def test_parse_gmail_message_without_headers() -> None:
    message = parse_gmail_message(
        {
            "id": "mensagem-002",
            "threadId": "conversa-002",
            "internalDate": "1766323200000",
            "payload": {},
        }
    )

    assert message.label_ids == ()
    assert message.summary.sender_email == ""
    assert message.summary.subject == ""


def test_parse_gmail_message_requires_id() -> None:
    with pytest.raises(ValueError, match="sem id"):
        parse_gmail_message({"payload": {"headers": []}})


class FakeTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get_json(self, url, *, params, headers):
        self.calls.append(
            {"url": url, "params": params, "headers": headers}
        )
        return self.responses.pop(0)


def _gmail_payload(message_id, internal_date_ms):
    return {
        "id": message_id,
        "threadId": f"conversa-{message_id}",
        "labelIds": ["INBOX"],
        "internalDate": str(internal_date_ms),
        "payload": {
            "headers": [
                {
                    "name": "From",
                    "value": "Loja Exemplo <ofertas@loja.example>",
                },
                {"name": "Subject", "value": "Ofertas"},
            ]
        },
    }


def test_gmail_client_lists_inbox_without_search_query() -> None:
    transport = FakeTransport(
        [
            {
                "messages": [{"id": "m1"}, {"id": "m2"}],
                "nextPageToken": "proxima-pagina",
            }
        ]
    )
    client = GmailClient(
        transport=transport,
        access_token_provider=lambda: "token-ficticio",
    )

    page = client.list_inbox_message_ids(max_results=2)

    assert page.message_ids == ("m1", "m2")
    assert page.next_page_token == "proxima-pagina"

    call = transport.calls[0]
    assert call["url"].endswith("/users/me/messages")
    assert call["params"] == {
        "labelIds": ["INBOX"],
        "maxResults": "2",
    }
    assert "q" not in call["params"]
    assert call["headers"]["Authorization"] == "Bearer token-ficticio"


def test_gmail_client_gets_only_metadata_headers() -> None:
    transport = FakeTransport([_gmail_payload("m1", 3000)])
    client = GmailClient(
        transport=transport,
        access_token_provider=lambda: "token-ficticio",
    )

    message = client.get_message_metadata("m1")

    assert message.message_id == "m1"
    assert message.summary.sender_email == "ofertas@loja.example"

    call = transport.calls[0]
    assert call["url"].endswith("/users/me/messages/m1")
    assert call["params"] == {
        "format": "metadata",
        "metadataHeaders": list(METADATA_HEADERS),
    }


def test_gmail_client_fetches_recent_and_filters_old_messages() -> None:
    transport = FakeTransport(
        [
            {
                "messages": [{"id": "m3"}, {"id": "m2"}],
                "nextPageToken": "pagina-2",
            },
            _gmail_payload("m3", 3000),
            _gmail_payload("m2", 2000),
            {"messages": [{"id": "m1"}]},
            _gmail_payload("m1", 1000),
        ]
    )
    client = GmailClient(
        transport=transport,
        access_token_provider=lambda: "token-ficticio",
    )

    messages = client.fetch_recent_messages(
        limit=10,
        since_ms=1500,
        page_size=2,
    )

    assert [message.message_id for message in messages] == ["m3", "m2"]


class FakeHttpResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            return self._payload
        return self._payload[:size]


def test_urllib_transport_builds_safe_gmail_request() -> None:
    captured = {}

    def fake_opener(request, timeout):
        captured["url"] = request.full_url
        captured["method"] = request.get_method()
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return FakeHttpResponse(
            json.dumps({"messages": [{"id": "m1"}]}).encode()
        )

    transport = UrllibGmailTransport(
        opener=fake_opener,
        timeout_seconds=7,
    )

    data = transport.get_json(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages",
        params={
            "labelIds": ["INBOX"],
            "metadataHeaders": ["From", "Subject"],
        },
        headers={"Authorization": "Bearer token-ficticio"},
    )

    assert data == {"messages": [{"id": "m1"}]}
    assert captured["method"] == "GET"
    assert captured["timeout"] == 7
    assert captured["authorization"] == "Bearer token-ficticio"
    assert "token-ficticio" not in captured["url"]
    assert "labelIds=INBOX" in captured["url"]
    assert "metadataHeaders=From" in captured["url"]
    assert "metadataHeaders=Subject" in captured["url"]


def test_urllib_transport_rejects_non_gmail_url() -> None:
    transport = UrllibGmailTransport(opener=lambda request, timeout: None)

    with pytest.raises(GmailApiError, match="URL não permitida"):
        transport.get_json(
            "https://evil.example/gmail/v1/users/me/messages",
            params={},
            headers={"Authorization": "Bearer token-ficticio"},
        )


def test_urllib_transport_limits_response_size() -> None:
    def fake_opener(request, timeout):
        return FakeHttpResponse(b"x" * 100)

    transport = UrllibGmailTransport(
        opener=fake_opener,
        max_response_bytes=10,
    )

    with pytest.raises(GmailApiError, match="resposta muito grande"):
        transport.get_json(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages",
            params={},
            headers={"Authorization": "Bearer token-ficticio"},
        )


def test_urllib_transport_hides_http_error_body() -> None:
    def fake_opener(request, timeout):
        raise HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b"detalhe sensivel token-ficticio"),
        )

    transport = UrllibGmailTransport(opener=fake_opener)

    with pytest.raises(GmailApiError) as error:
        transport.get_json(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages",
            params={},
            headers={"Authorization": "Bearer token-ficticio"},
        )

    assert error.value.status_code == 401
    assert "401" in str(error.value)
    assert "token-ficticio" not in str(error.value)
    assert "detalhe sensivel" not in str(error.value)