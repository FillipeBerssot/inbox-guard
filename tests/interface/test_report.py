from pathlib import Path

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.interface.report import format_summary

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def test_format_suspicious_email_report_masks_unsubscribe_token() -> None:
    summary = analyze_email_file(FIXTURES_DIR / "suspicious_marketing.eml")

    report = format_summary(summary)

    assert "Remetente: Loja Exemplo <ofertas@loja.example>" in report
    assert "Assunto: Oferta imperdível, confirme agora" in report
    assert "SPF: fail" in report
    assert "DKIM: fail" in report
    assert "DMARC: fail" in report
    assert "Autenticação falhou" in report
    assert "URL de descadastro insegura" in report
    assert "Domínio de descadastro diferente" in report
    assert "http://descadastro.example.net/unsubscribe?***" in report
    assert "ficticio-suspeito" not in report


def test_format_marketing_email_report_masks_unsubscribe_token() -> None:
    summary = analyze_email_file(FIXTURES_DIR / "marketing_one_click.eml")

    report = format_summary(summary)

    assert "Descadastro one-click: sim" in report
    assert "https://loja.example/unsubscribe?***" in report
    assert "ficticio-001" not in report
    assert "Alertas: nenhum" in report