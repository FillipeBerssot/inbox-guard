"""Interface de linha de comando do Inbox Guard."""

import argparse
import sys
from pathlib import Path

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.interface.report import format_summary


def main(argv: list[str] | None = None) -> int:
    """Analisa um arquivo .eml e imprime o relatório mascarado."""
    parser = argparse.ArgumentParser(
        prog="inbox-guard",
        description=(
            "Analisa um arquivo .eml local sem acessar a rede "
            "e imprime um relatório com tokens mascarados."
        ),
    )
    parser.add_argument(
        "email_file",
        type=Path,
        help="caminho do arquivo .eml que será analisado",
    )

    args = parser.parse_args(argv)

    try:
        summary = analyze_email_file(args.email_file)
    except OSError as error:
        reason = error.strerror or str(error)
        print(
            f"Erro: não foi possível ler {args.email_file}: {reason}",
            file=sys.stderr,
        )
        return 2

    print(format_summary(summary))
    return 0