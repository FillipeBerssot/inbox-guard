"""Testes da sincronização de metadados do Gmail."""

import pytest

from inbox_guard.domain.analyzer import analyze_headers
from inbox_guard.integrations.gmail import GmailMessage
from inbox_guard.integrations.gmail_sync import fetch_gmail_groups


class FakeTokenProvider:
    def get_access_token(self):
        return "token-ficticio"


class FakeGmailClient:
    def __init__(self, messages):
        self.messages = messages
        self.calls = []

    def fetch_recent_messages(self, *, limit, since_ms, page_size):
        self.calls.append(
            {
                "limit": limit,
                "since_ms": since_ms,
                "page_size": page_size,
            }
        )
        return self.messages


def _message(
        message_id, 
        sender,
        subject, 
        list_id=None,
        internal_date_ms=1_800_000_000_000,
    ):
    headers = [
        ("From", sender),
        ("Subject", subject),
        (
            "Authentication-Results",
            "mx.google.com; spf=pass; dkim=pass; dmarc=pass",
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

    return GmailMessage(
        message_id=message_id,
        thread_id=f"conversa-{message_id}",
        label_ids=("INBOX",),
        internal_date_ms=internal_date_ms,
        summary=analyze_headers(headers),
    )


def test_fetch_gmail_groups_groups_recent_metadata():
    messages = (
        _message(
            "m1",
            "Loja Exemplo <ofertas@loja.example>",
            "Ofertas de hoje",
            "ofertas.loja.example",
        ),
        _message(
            "m2",
            "Loja Exemplo <ofertas@loja.example>",
            "Ofertas de amanhã",
            "ofertas.loja.example",
        ),
        _message(
            "m3",
            "Loja Exemplo <pedidos@loja.example>",
            "Pedido confirmado",
        ),
    )
    gmail_client = FakeGmailClient(messages)
    captured_provider = {}

    def gmail_client_factory(access_token_provider):
        captured_provider["provider"] = access_token_provider
        return gmail_client

    groups = fetch_gmail_groups(
        token_provider=FakeTokenProvider(),
        gmail_client_factory=gmail_client_factory,
        clock=lambda: 1_800_000_000,
        days=30,
        limit=200,
    )

    assert captured_provider["provider"]() == "token-ficticio"
    assert gmail_client.calls == [
        {
            "limit": 200,
            "since_ms": (1_800_000_000 - 30 * 86_400) * 1_000,
            "page_size": 100,
        }
    ]
    assert len(groups) == 2
    assert groups[0].key.account_id == "gmail"
    assert groups[0].key.sender_email == "ofertas@loja.example"
    assert groups[0].key.list_id == "ofertas.loja.example"
    assert groups[0].message_count == 2
    assert groups[1].key.sender_email == "pedidos@loja.example"
    assert groups[1].message_count == 1


def test_fetch_gmail_groups_rejects_invalid_period():
    with pytest.raises(ValueError, match="dias"):
        fetch_gmail_groups(
            token_provider=FakeTokenProvider(),
            gmail_client_factory=lambda provider: FakeGmailClient(()),
            clock=lambda: 1_800_000_000,
            days=0,
        )



def test_fetch_gmail_groups_uses_newest_message_as_representative():
    messages = (
        _message(
            "m-nova",
            "Loja Exemplo <ofertas@loja.example>",
            "Oferta nova",
            "ofertas.loja.example",
            internal_date_ms=2_000,
        ),
        _message(
            "m-antiga",
            "Loja Exemplo <ofertas@loja.example>",
            "Oferta antiga",
            "ofertas.loja.example",
            internal_date_ms=1_000,
        ),
    )

    groups = fetch_gmail_groups(
        token_provider=FakeTokenProvider(),
        gmail_client_factory=lambda provider: FakeGmailClient(messages),
        clock=lambda: 1_800_000_000,
    )

    assert len(groups) == 1
    assert groups[0].representative_summary.subject == "Oferta nova"
    assert groups[0].subjects == ("Oferta antiga", "Oferta nova")