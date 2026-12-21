"""Formatação segura de resumos de e-mail para leitura humana."""

from urllib.parse import urlsplit

from inbox_guard.domain.analyzer import EmailSummary

WARNING_LABELS = {
    "authentication_failed": "Autenticação falhou",
    "insecure_unsubscribe_url": "URL de descadastro insegura",
    "unsubscribe_domain_mismatch": "Domínio de descadastro diferente",
}


def format_summary(summary: EmailSummary) -> str:
    """Transforma um EmailSummary em texto legível e sem tokens."""
    if summary.sender_name:
        sender = f"{summary.sender_name} <{summary.sender_email}>"
    else:
        sender = summary.sender_email

    one_click = "sim" if summary.one_click_unsubscribe else "não"

    lines = [
        f"Remetente: {sender}",
        f"Assunto: {summary.subject}",
        f"SPF: {summary.authentication.spf or 'não informado'}",
        f"DKIM: {summary.authentication.dkim or 'não informado'}",
        f"DMARC: {summary.authentication.dmarc or 'não informado'}",
        f"Descadastro one-click: {one_click}",
    ]

    if summary.unsubscribe_urls:
        lines.append("URLs de descadastro:")
        lines.extend(
            f"- {_mask_url(url)}" for url in summary.unsubscribe_urls
        )
    else:
        lines.append("URLs de descadastro: nenhuma")

    if summary.unsubscribe_mailtos:
        lines.append("E-mails de descadastro:")
        lines.extend(
            f"- {_mask_mailto(mailto)}"
            for mailto in summary.unsubscribe_mailtos
        )
    else:
        lines.append("E-mails de descadastro: nenhum")

    if summary.warnings:
        lines.append("Alertas:")
        lines.extend(
            f"- {WARNING_LABELS.get(warning, warning)}"
            for warning in summary.warnings
        )
    else:
        lines.append("Alertas: nenhum")

    return "\n".join(lines)


def _mask_url(url: str) -> str:
    """Mantém esquema, host e caminho, mas esconde query e fragmento."""
    parts = urlsplit(url)
    host = parts.hostname or ""

    if parts.port:
        host = f"{host}:{parts.port}"

    masked = f"{parts.scheme}://{host}{parts.path}"

    if parts.query:
        masked += "?***"

    if parts.fragment:
        masked += "#***"

    return masked


def _mask_mailto(mailto: str) -> str:
    """Mantém o endereço mailto, mas esconde seus parâmetros."""
    address, separator, _parameters = mailto.partition("?")

    if separator:
        return f"{address}?***"

    return address