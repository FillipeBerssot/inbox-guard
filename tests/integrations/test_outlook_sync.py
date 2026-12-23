"""Testes da sincronização de metadados do Outlook/Hotmail."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from inbox_guard.domain.analyzer import analyze_headers
from inbox_guard.integrations.outlook import OutlookMessage
from inbox_guard.integrations.outlook_sync import fetch_outlook_groups


class FakeTokenProvider:
    def __init__(self):
        self.calls = 0

    def get_access_token(self):
        self.calls += 1
        return "token-microsoft-ficticio"


class FakeOutlookClient:
    def __init__(self, messages):
        self.messages = messages
        self.calls = []

    def fetch_recent_messages(self, access_token, *, limit, since):
        self.calls.append(
            {
                "access_token": access_token,
                "limit": limit,
                "since": since,
            }
        )
        return self.messages


def _message(
    message_id,
    sender,
    subject,
    list_id=None,
    received_at=None,
):
    received_at = received_at or datetime(2027, 1, 15, tzinfo=UTC)
    headers = [
        ("From", sender),
        ("Subject", subject),
        (
            "Authentication-Results",
            "mx.outlook.com; spf=pass; dkim=pass; dmarc=pass",
        ),
    ]
    if list_id:
        headers.extend(
            [
                ("List-ID", f"Lista <{list_id}>"),
                (
                    "List-Unsubscribe",
                    "<https://loja.example/unsubscribe?token=ficticio>",
                ),
                (
                    "List-Unsubscribe-Post",
                    "List-Unsubscribe=One-Click",
                ),
            ]
        )

    summary = replace(
        analyze_headers(headers),
        received_at=received_at,
    )
    return OutlookMessage(
        message_id=message_id,
        conversation_id=f"conversa-{message_id}",
        received_at=received_at,
        summary=summary,
    )


def test_fetch_outlook_groups_groups_recent_metadata():
    messages = (
        _message(
            "m2",
            "Loja Exemplo <ofertas@loja.example>",
            "Ofertas de amanhã",
            "ofertas.loja.example",
            received_at=datetime(2027, 1, 15, tzinfo=UTC),
        ),
        _message(
            "m1",
            "Loja Exemplo <ofertas@loja.example>",
            "Ofertas de hoje",
            "ofertas.loja.example",
            received_at=datetime(2027, 1, 14, tzinfo=UTC),
        ),
        _message(
            "m3",
            "Loja Exemplo <pedidos@loja.example>",
            "Pedido confirmado",
            received_at=datetime(2027, 1, 15, tzinfo=UTC),
        ),
    )
    token_provider = FakeTokenProvider()
    outlook_client = FakeOutlookClient(messages)
    now = datetime(2027, 1, 15, 12, tzinfo=UTC)

    groups = fetch_outlook_groups(
        token_provider=token_provider,
        outlook_client=outlook_client,
        clock=lambda: now.timestamp(),
        days=30,
        limit=200,
    )

    assert token_provider.calls == 1
    assert outlook_client.calls == [
        {
            "access_token": "token-microsoft-ficticio",
            "limit": 200,
            "since": now - timedelta(days=30),
        }
    ]
    assert len(groups) == 2
    assert groups[0].key.account_id == "outlook"
    assert groups[0].key.sender_email == "ofertas@loja.example"
    assert groups[0].key.list_id == "ofertas.loja.example"
    assert groups[0].message_count == 2
    assert groups[0].subjects == (
        "Ofertas de hoje",
        "Ofertas de amanhã",
    )
    assert groups[0].representative_summary.subject == (
        "Ofertas de amanhã"
    )
    assert groups[0].latest_message_at == datetime(
        2027,
        1,
        15,
        tzinfo=UTC,
    )
    assert groups[1].key.sender_email == "pedidos@loja.example"
    assert groups[1].message_count == 1


def test_fetch_outlook_groups_rejects_invalid_period():
    with pytest.raises(ValueError, match="dias"):
        fetch_outlook_groups(
            token_provider=FakeTokenProvider(),
            outlook_client=FakeOutlookClient(()),
            clock=lambda: 1_800_000_000,
            days=0,
        )


def test_fetch_outlook_groups_rejects_invalid_limit():
    with pytest.raises(ValueError, match="limite"):
        fetch_outlook_groups(
            token_provider=FakeTokenProvider(),
            outlook_client=FakeOutlookClient(()),
            clock=lambda: 1_800_000_000,
            limit=0,
        )