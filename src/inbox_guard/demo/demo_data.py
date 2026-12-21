"""Dados fictícios para demonstrar o painel sem conta real."""

from inbox_guard.domain.analyzer import AuthenticationSummary, EmailSummary
from inbox_guard.domain.review import SenderGroup, group_summaries


def demo_groups() -> tuple[SenderGroup, ...]:
    """Retorna grupos fictícios das três categorias."""
    passed = AuthenticationSummary(
        spf="pass",
        dkim="pass",
        dmarc="pass",
    )
    failed = AuthenticationSummary(
        spf="fail",
        dkim="fail",
        dmarc="fail",
    )

    summaries = [
        EmailSummary(
            sender_name="Loja Exemplo",
            sender_email="ofertas@loja.example",
            sender_domain="loja.example",
            subject="Ofertas da semana",
            list_id="ofertas.loja.example",
            unsubscribe_urls=(
                "https://loja.example/unsubscribe"
                "?token=token-ficticio-001",
            ),
            unsubscribe_mailtos=(
                "mailto:unsubscribe@loja.example",
            ),
            one_click_unsubscribe=True,
            authentication=passed,
            warnings=(),
        ),
        EmailSummary(
            sender_name="Loja Exemplo",
            sender_email="ofertas@loja.example",
            sender_domain="loja.example",
            subject="Últimas horas da promoção",
            list_id="ofertas.loja.example",
            unsubscribe_urls=(
                "https://loja.example/unsubscribe"
                "?token=token-ficticio-002",
            ),
            unsubscribe_mailtos=(
                "mailto:unsubscribe@loja.example",
            ),
            one_click_unsubscribe=True,
            authentication=passed,
            warnings=(),
        ),
        EmailSummary(
            sender_name="Loja Exemplo",
            sender_email="pedidos@loja.example",
            sender_domain="loja.example",
            subject="Seu pedido foi confirmado",
            list_id=None,
            unsubscribe_urls=(),
            unsubscribe_mailtos=(),
            one_click_unsubscribe=False,
            authentication=passed,
            warnings=(),
        ),
        EmailSummary(
            sender_name="Loja Exemplo",
            sender_email="alertas@loja.example",
            sender_domain="loja.example",
            subject="Oferta imperdível, confirme agora",
            list_id="alertas.loja.example",
            unsubscribe_urls=(
                "http://descadastro.example.net/unsubscribe"
                "?token=token-ficticio-suspeito",
            ),
            unsubscribe_mailtos=(),
            one_click_unsubscribe=False,
            authentication=failed,
            warnings=(
                "authentication_failed",
                "insecure_unsubscribe_url",
                "unsubscribe_domain_mismatch",
            ),
        ),
    ]

    return group_summaries(
        summaries,
        account_id="demonstracao",
    )