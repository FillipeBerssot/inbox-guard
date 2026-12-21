import pytest

from inbox_guard.integrations.gmail import parse_gmail_message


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