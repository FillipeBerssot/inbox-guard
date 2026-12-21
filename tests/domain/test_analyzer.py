from pathlib import Path

from inbox_guard.domain.analyzer import analyze_email_file

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"

def test_analyze_marketing_one_click_email() -> None:
    summary = analyze_email_file(
        FIXTURES_DIR / "marketing_one_click.eml"
    )

    assert summary.sender_name == "Loja Exemplo"
    assert summary.sender_email == "ofertas@loja.example"
    assert summary.sender_domain == "loja.example"
    assert summary.subject == "Ofertas da semana"
    assert summary.list_id == "ofertas.loja.example"
    assert summary.unsubscribe_urls == (
        "https://loja.example/unsubscribe?token=ficticio-001",
    )
    assert summary.unsubscribe_mailtos == (
        "mailto:unsubscribe@loja.example?subject=unsubscribe",
    )
    assert summary.one_click_unsubscribe is True
    assert summary.authentication.spf == "pass"
    assert summary.authentication.dkim == "pass"
    assert summary.authentication.dmarc == "pass"
    assert summary.warnings == ()
    

def test_analyze_transactional_email_without_unsubscribe() -> None:
    summary = analyze_email_file(
        FIXTURES_DIR / "transactional_no_unsubscribe.eml"
    )

    assert summary.sender_name == "Loja Exemplo"
    assert summary.sender_email == "pedidos@loja.example"
    assert summary.sender_domain == "loja.example"
    assert summary.subject == "Seu pedido foi confirmado"
    assert summary.list_id is None
    assert summary.unsubscribe_urls == ()
    assert summary.unsubscribe_mailtos == ()
    assert summary.one_click_unsubscribe is False
    assert summary.authentication.spf == "pass"
    assert summary.authentication.dkim == "pass"
    assert summary.authentication.dmarc == "pass"
    assert summary.warnings == ()


def test_analyze_suspicious_marketing_email() -> None:
    summary = analyze_email_file(FIXTURES_DIR / "suspicious_marketing.eml")

    assert summary.sender_email == "ofertas@loja.example"
    assert summary.unsubscribe_urls == (
        "http://descadastro.example.net/unsubscribe?token=ficticio-suspeito",
    )
    assert summary.one_click_unsubscribe is False
    assert summary.authentication.spf == "fail"
    assert summary.authentication.dkim == "fail"
    assert summary.authentication.dmarc == "fail"
    assert summary.warnings == (
        "authentication_failed",
        "insecure_unsubscribe_url",
        "unsubscribe_domain_mismatch",
    )