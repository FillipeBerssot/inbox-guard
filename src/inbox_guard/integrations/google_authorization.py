"""Fluxo local de autorização OAuth do Google."""

import secrets
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Protocol
from urllib.parse import parse_qs, urlsplit

from inbox_guard.integrations.google_oauth import (
    GoogleOAuthClient,
    GoogleOAuthConfig,
    code_challenge_for_verifier,
    generate_code_verifier,
    generate_state,
)
from inbox_guard.storage.credential_store import (
    StoredGoogleCredentials,
)

CALLBACK_PATH = "/oauth/callback"


class GoogleAuthorizationError(RuntimeError):
    """Erro seguro durante a autorização local do Google."""


class CallbackReceiver(Protocol):
    """Contrato para receber o código de autorização."""

    @property
    def redirect_uri(self) -> str:
        ...

    def receive_code(self, *, expected_state: str) -> str:
        ...


class CredentialSaver(Protocol):
    """Contrato mínimo para salvar credenciais autorizadas."""

    def save_google_credentials(
        self,
        credentials: StoredGoogleCredentials,
    ) -> None:
        ...


def parse_callback_query(query: str, *, expected_state: str) -> str:
    """Valida o retorno OAuth e extrai o código de autorização."""
    params = parse_qs(query, keep_blank_values=True)

    received_state = _single_value(params, "state")
    if received_state is None or not secrets.compare_digest(
        received_state,
        expected_state,
    ):
        raise GoogleAuthorizationError(
            "Retorno OAuth com state inválido. Autorização descartada."
        )

    error = _single_value(params, "error")
    if error:
        raise GoogleAuthorizationError(
            f"Google recusou a autorização: {error}."
        )

    code = _single_value(params, "code")
    if not code:
        raise GoogleAuthorizationError(
            "Retorno OAuth sem código de autorização."
        )

    return code


class LoopbackCallbackReceiver:
    """Recebe um único retorno OAuth em 127.0.0.1."""

    def __init__(self, *, timeout_seconds: float = 300) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds deve ser positivo.")

        self._timeout_seconds = timeout_seconds
        self._server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
        self._server.timeout = timeout_seconds
        self._server.expected_state = ""
        self._server.authorization_code = None
        self._server.authorization_error = None

    @property
    def redirect_uri(self) -> str:
        port = self._server.server_address[1]
        return f"http://127.0.0.1:{port}{CALLBACK_PATH}"

    def receive_code(self, *, expected_state: str) -> str:
        self._server.expected_state = expected_state

        try:
            self._server.handle_request()
        except TimeoutError:
            raise GoogleAuthorizationError(
                "Tempo esgotado aguardando autorização no navegador."
            ) from None
        finally:
            self._server.server_close()

        if self._server.authorization_error is not None:
            raise self._server.authorization_error

        if self._server.authorization_code is None:
            raise GoogleAuthorizationError(
                "Nenhum retorno OAuth válido foi recebido."
            )

        return self._server.authorization_code


class _CallbackHandler(BaseHTTPRequestHandler):
    server_version = "InboxGuard"
    sys_version = ""

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        expected_host = f"127.0.0.1:{self.server.server_address[1]}"

        if self.headers.get("Host") != expected_host:
            self._send_page(
                400,
                "Retorno inválido",
                "O retorno de autorização não foi aceito.",
            )
            self.server.authorization_error = GoogleAuthorizationError(
                "Retorno OAuth com Host inválido."
            )
            return

        if parsed.path != CALLBACK_PATH:
            self._send_page(
                404,
                "Não encontrado",
                "Este endereço não recebe autorização.",
            )
            self.server.authorization_error = GoogleAuthorizationError(
                "Retorno OAuth em caminho inválido."
            )
            return

        try:
            code = parse_callback_query(
                parsed.query,
                expected_state=self.server.expected_state,
            )
        except GoogleAuthorizationError as error:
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


def authorize_google_account(
    *,
    config: GoogleOAuthConfig,
    oauth_client: GoogleOAuthClient,
    credential_store: CredentialSaver,
    callback_receiver: CallbackReceiver,
    browser_opener: Callable[[str], bool] = webbrowser.open,
    state_factory: Callable[[], str] = generate_state,
    code_verifier_factory: Callable[[], str] = generate_code_verifier,
) -> StoredGoogleCredentials:
    """Executa autorização no navegador e salva tokens no cofre."""
    state = state_factory()
    code_verifier = code_verifier_factory()
    code_challenge = code_challenge_for_verifier(code_verifier)

    authorization_url = oauth_client.build_authorization_url(
        redirect_uri=callback_receiver.redirect_uri,
        state=state,
        code_challenge=code_challenge,
    )

    if not browser_opener(authorization_url):
        raise GoogleAuthorizationError(
            "Não foi possível abrir o navegador para autorizar."
        )

    code = callback_receiver.receive_code(expected_state=state)

    tokens = oauth_client.exchange_code(
        code=code,
        redirect_uri=callback_receiver.redirect_uri,
        code_verifier=code_verifier,
    )

    credentials = StoredGoogleCredentials(
        config=config,
        tokens=tokens,
        account_email=None,
    )
    credential_store.save_google_credentials(credentials)
    return credentials


def _single_value(
    params: dict[str, list[str]],
    name: str,
) -> str | None:
    values = params.get(name)
    if not values or len(values) != 1:
        return None
    return values[0]