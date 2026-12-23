"""Fluxo local genérico de autorização OAuth."""

import secrets
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

from inbox_guard.integrations.google_oauth import (
    OAuthTokens,
    code_challenge_for_verifier,
    generate_code_verifier,
    generate_state,
)

CALLBACK_PATH = "/oauth/callback"


class OAuthAuthorizationError(RuntimeError):
    """Erro seguro durante uma autorização OAuth local."""


class CallbackReceiver(Protocol):
    """Contrato para receber o código de autorização."""

    @property
    def redirect_uri(self) -> str:
        ...

    def receive_code(self, *, expected_state: str) -> str:
        ...


class OAuthClient(Protocol):
    """Contrato mínimo de um cliente OAuth com PKCE."""

    def build_authorization_url(
        self,
        *,
        redirect_uri: str,
        state: str,
        code_challenge: str,
    ) -> str:
        ...

    def exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> OAuthTokens:
        ...


def parse_callback_query(
    query: str,
    *,
    expected_state: str,
    provider_name: str,
    error_type: type[OAuthAuthorizationError] = OAuthAuthorizationError,
) -> str:
    """Valida o retorno OAuth e extrai o código de autorização."""
    params = parse_qs(query, keep_blank_values=True)

    received_state = _single_value(params, "state")
    if received_state is None or not secrets.compare_digest(
        received_state,
        expected_state,
    ):
        raise error_type(
            "Retorno OAuth com state inválido. Autorização descartada."
        )

    error = _single_value(params, "error")
    if error:
        raise error_type(
            f"{provider_name} recusou a autorização: {error}."
        )

    code = _single_value(params, "code")
    if not code:
        raise error_type(
            "Retorno OAuth sem código de autorização."
        )

    return code


class LoopbackCallbackReceiver:
    """Recebe um único retorno OAuth escutando só em 127.0.0.1."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 300,
        redirect_hostname: str = "127.0.0.1",
        provider_name: str = "OAuth",
        error_type: type[OAuthAuthorizationError] = OAuthAuthorizationError,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds deve ser positivo.")
        if redirect_hostname not in {"127.0.0.1", "localhost"}:
            raise ValueError("redirect_hostname precisa ser local.")

        self._timeout_seconds = timeout_seconds
        self._redirect_hostname = redirect_hostname
        self._error_type = error_type
        self._server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
        self._server.timeout = timeout_seconds
        self._server.expected_state = ""
        self._server.authorization_code = None
        self._server.authorization_error = None
        self._server.redirect_hostname = redirect_hostname
        self._server.provider_name = provider_name
        self._server.error_type = error_type

    @property
    def redirect_uri(self) -> str:
        port = self._server.server_address[1]
        return f"http://{self._redirect_hostname}:{port}{CALLBACK_PATH}"

    def receive_code(self, *, expected_state: str) -> str:
        self._server.expected_state = expected_state

        try:
            self._server.handle_request()
        except TimeoutError:
            raise self._error_type(
                "Tempo esgotado aguardando autorização no navegador."
            ) from None
        finally:
            self._server.server_close()

        if self._server.authorization_error is not None:
            raise self._server.authorization_error

        if self._server.authorization_code is None:
            raise self._error_type(
                "Nenhum retorno OAuth válido foi recebido."
            )

        return self._server.authorization_code


class _CallbackHandler(BaseHTTPRequestHandler):
    server_version = "InboxGuard"
    sys_version = ""

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        expected_host = (
            f"{self.server.redirect_hostname}:"
            f"{self.server.server_address[1]}"
        )

        if self.headers.get("Host") != expected_host:
            self._send_page(
                400,
                "Retorno inválido",
                "O retorno de autorização não foi aceito.",
            )
            self.server.authorization_error = self.server.error_type(
                "Retorno OAuth com Host inválido."
            )
            return

        if parsed.path != CALLBACK_PATH:
            self._send_page(
                404,
                "Não encontrado",
                "Este endereço não recebe autorização.",
            )
            self.server.authorization_error = self.server.error_type(
                "Retorno OAuth em caminho inválido."
            )
            return

        try:
            code = parse_callback_query(
                parsed.query,
                expected_state=self.server.expected_state,
                provider_name=self.server.provider_name,
                error_type=self.server.error_type,
            )
        except OAuthAuthorizationError as error:
            self.server.authorization_error = error
            self._send_page(
                400,
                "Autorização não concluída",
                "Volte ao terminal do Inbox Guard para ver o erro.",
            )
            return

        self.server.authorization_code = code
        self._send_page(
            200,
            "Autorização recebida",
            "Você já pode fechar esta aba e voltar ao Inbox Guard.",
        )

    def log_message(self, format: str, *args: object) -> None:
        return None

    def _send_page(self, status: int, title: str, message: str) -> None:
        body = (
            "<!doctype html>"
            '<html lang="pt-BR"><head><meta charset="utf-8">'
            f"<title>{title}</title></head>"
            f"<body><h1>{title}</h1><p>{message}</p></body></html>"
        ).encode()

        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)


def run_oauth_authorization(
    *,
    oauth_client: OAuthClient,
    callback_receiver: CallbackReceiver,
    browser_opener: Callable[[str], bool] = webbrowser.open,
    state_factory: Callable[[], str] = generate_state,
    code_verifier_factory: Callable[[], str] = generate_code_verifier,
    error_type: type[OAuthAuthorizationError] = OAuthAuthorizationError,
) -> OAuthTokens:
    """Executa autorização no navegador e troca o código por tokens."""
    state = state_factory()
    code_verifier = code_verifier_factory()
    code_challenge = code_challenge_for_verifier(code_verifier)

    authorization_url = oauth_client.build_authorization_url(
        redirect_uri=callback_receiver.redirect_uri,
        state=state,
        code_challenge=code_challenge,
    )

    if not browser_opener(authorization_url):
        raise error_type(
            "Não foi possível abrir o navegador para autorizar."
        )

    code = callback_receiver.receive_code(expected_state=state)

    return oauth_client.exchange_code(
        code=code,
        redirect_uri=callback_receiver.redirect_uri,
        code_verifier=code_verifier,
    )


def _single_value(
    params: dict[str, list[str]],
    name: str,
) -> str | None:
    values = params.get(name)
    if not values or len(values) != 1:
        return None
    return values[0]