from pathlib import Path

from inbox_guard.interface.cli import main

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def test_cli_prints_masked_report(capsys) -> None:
    fixture = FIXTURES_DIR / "suspicious_marketing.eml"

    exit_code = main([str(fixture)])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Remetente: Loja Exemplo <ofertas@loja.example>" in captured.out
    assert "http://descadastro.example.net/unsubscribe?***" in captured.out
    assert "ficticio-suspeito" not in captured.out
    assert captured.err == ""


def test_cli_returns_error_for_missing_file(capsys) -> None:
    missing_file = FIXTURES_DIR / "nao-existe.eml"

    exit_code = main([str(missing_file)])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == ""
    assert "Erro:" in captured.err
    assert "nao-existe.eml" in captured.err