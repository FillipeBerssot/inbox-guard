"""OAuth do Google para acesso mínimo aos metadados do Gmail."""

import base64
import hashlib
import json
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

GMAIL_METADATA_SCOPE = "https://www.googleapis.com/auth/gmail.metadata"

AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"


class GoogleOAuthError(RuntimeError):
    """Erro seguro no fluxo OAuth do Google."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class GoogleOAuthConfig:
    client_id: str
    client_secret: str = field(repr=False)

    def __post_init__(self) -> None:
        if not self.client_id.strip():
            raise ValueError("client_id não pode ser vazio.")
        if not self.client_secret.strip():
            raise ValueError("client_secret não pode ser vazio.")


@dataclass(frozen=True, slots=True)
class OAuthTokens:
    access_token: str = field(repr=False)
    refresh_token: str | None = field(repr=False)
    expires_at: int
    scope: str
    token_type: str = "Bearer"


class GoogleOAuthTransport(Protocol):
    """Contrato mínimo para POST de formulário no OAuth do Google."""

    def post_form(
        self,
        url: str,
        *,
        data: Mapping[str, str],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...


class UrllibGoogleOAuthTransport:
    """Transporte HTTP real para os endpoints OAuth do Google."""

    def __init__(
        self,
        *,
        opener: Callable[..., Any] = urlopen,
        timeout_seconds: float = 15,
        max_response_bytes: int = 100_000,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds deve ser positivo.")
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes deve ser positivo.")

        self._opener = opener
        self._timeout_seconds = timeout_seconds
        self._max_response_bytes = max_response_bytes

    def post_form(
        self,
        url: str,
        *,
        data: Mapping[str, str],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        _validate_google_oauth_url(url)

        body = urlencode(data).encode("utf-8")
        request = Request(
            url,
            data=body,
            headers={
                **headers,
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "InboxGuard/0.1",
            },
            method="POST",
        )

        try:
            with self._opener(
                request,
                timeout=self._timeout_seconds,
            ) as response:
                payload = response.read(self._max_response_bytes + 1)
        except HTTPError as error:
            raise GoogleOAuthError(
                f"OAuth do Google respondeu HTTP {error.code}.",
                status_code=error.code,
            ) from None
        except URLError:
            raise GoogleOAuthError(
                "Falha de rede ao falar com o OAuth do Google."
            ) from None
        except TimeoutError:
            raise GoogleOAuthError(
                "Tempo esgotado ao falar com o OAuth do Google."
            ) from None

        if len(payload) > self._max_response_bytes:
            raise GoogleOAuthError(
                "OAuth do Google retornou resposta muito grande."
            )

        if not payload.strip():
            return {}

        try:
            parsed = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise GoogleOAuthError(
                "OAuth do Google retornou JSON inválido."
            ) from None

        if not isinstance(parsed, dict):
            raise GoogleOAuthError(
                "OAuth do Google retornou formato inesperado."
            )

        return parsed

def generate_state() -> str:
    """Gera um state aleatório para uma tentativa de autorização."""
    return secrets.token_urlsafe(32)


def generate_code_verifier() -> str:
    """Gera o verificador secreto do PKCE."""
    return secrets.token_urlsafe(64)


def code_challenge_for_verifier(code_verifier: str) -> str:
    """Calcula o desafio PKCE S256 a partir do verificador."""
    if not code_verifier:
        raise ValueError("code_verifier não pode ser vazio.")

    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class GoogleOAuthClient:
    """Cliente OAuth somente para metadados do Gmail."""

    def __init__(
        self,
        *,
        config: GoogleOAuthConfig,
        transport: GoogleOAuthTransport,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._config = config
        self._transport = transport
        self._clock = clock

    def build_authorization_url(
        self,
        *,
        redirect_uri: str,
        state: str,
        code_challenge: str,
    ) -> str:
        _validate_loopback_redirect_uri(redirect_uri)

        if not state.strip():
            raise ValueError("state não pode ser vazio.")
        if not code_challenge.strip():
            raise ValueError("code_challenge não pode ser vazio.")

        params = {
            "client_id": self._config.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": GMAIL_METADATA_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{AUTHORIZATION_URL}?{urlencode(params)}"

    def exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> OAuthTokens:
        _validate_loopback_redirect_uri(redirect_uri)

        if not code.strip():
            raise ValueError("code não pode ser vazio.")
        if not code_verifier.strip():
            raise ValueError("code_verifier não pode ser vazio.")

        data = self._transport.post_form(
            TOKEN_URL,
            data={
                "client_id": self._config.client_id,
                "client_secret": self._config.client_secret,
                "code": code,
                "code_verifier": code_verifier,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
            headers={"Accept": "application/json"},
        )

        tokens = self._parse_tokens(data, previous_refresh_token=None)

        if tokens.refresh_token is None:
            raise GoogleOAuthError(
                "Google não retornou refresh token. "
                "É necessário autorizar novamente."
            )

        return tokens

    def refresh_access_token(self, refresh_token: str) -> OAuthTokens:
        if not refresh_token.strip():
            raise ValueError("refresh_token não pode ser vazio.")

        data = self._transport.post_form(
            TOKEN_URL,
            data={
                "client_id": self._config.client_id,
                "client_secret": self._config.client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            headers={"Accept": "application/json"},
        )

        return self._parse_tokens(
            data,
            previous_refresh_token=refresh_token,
        )

    def revoke_token(self, token: str) -> None:
        if not token.strip():
            raise ValueError("token não pode ser vazio.")

        self._transport.post_form(
            REVOKE_URL,
            data={"token": token},
            headers={"Accept": "application/json"},
        )

    def _parse_tokens(
        self,
        data: Mapping[str, Any],
        *,
        previous_refresh_token: str | None,
    ) -> OAuthTokens:
        access_token = _required_text(data, "access_token")
        refresh_token = _optional_text(data, "refresh_token")
        scope = _required_text(data, "scope")
        token_type = _optional_text(data, "token_type") or "Bearer"
        expires_in = _positive_int(data.get("expires_in"))

        if set(scope.split()) != {GMAIL_METADATA_SCOPE}:
            raise GoogleOAuthError(
                "Google retornou escopo diferente do permitido."
            )

        if token_type.lower() != "bearer":
            raise GoogleOAuthError("Google retornou tipo de token inesperado.")

        return OAuthTokens(
            access_token=access_token,
            refresh_token=refresh_token or previous_refresh_token,
            expires_at=int(self._clock()) + expires_in,
            scope=scope,
            token_type="Bearer",
        )


def _validate_loopback_redirect_uri(redirect_uri: str) -> None:
    parsed = urlsplit(redirect_uri)

    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.port is None
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise GoogleOAuthError(
            "URI de retorno OAuth precisa ser loopback local com porta."
        )


def _required_text(data: Mapping[str, Any], field_name: str) -> str:
    value = data.get(field_name)

    if not isinstance(value, str) or not value.strip():
        raise GoogleOAuthError(
            f"Resposta OAuth do Google sem {field_name} válido."
        )

    return value.strip()


def _optional_text(data: Mapping[str, Any], field_name: str) -> str | None:
    value = data.get(field_name)

    if not isinstance(value, str) or not value.strip():
        return None

    return value.strip()


def _positive_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise GoogleOAuthError(
            "Resposta OAuth do Google sem expires_in válido."
        )

    return value

def _validate_google_oauth_url(url: str) -> None:
    parsed = urlsplit(url)

    if (
        parsed.scheme != "https"
        or parsed.hostname != "oauth2.googleapis.com"
        or parsed.path not in {"/token", "/revoke"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise GoogleOAuthError("URL não permitida para o OAuth do Google.")