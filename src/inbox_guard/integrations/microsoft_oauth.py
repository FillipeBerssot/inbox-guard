"""OAuth da Microsoft para leitura básica do Outlook/Hotmail."""

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from inbox_guard.integrations.google_oauth import OAuthTokens

MICROSOFT_MAIL_READ_BASIC_SCOPE = (
    "https://graph.microsoft.com/Mail.ReadBasic"
)
MICROSOFT_OAUTH_SCOPE = (
    f"offline_access {MICROSOFT_MAIL_READ_BASIC_SCOPE}"
)

AUTHORIZATION_URL = (
    "https://login.microsoftonline.com/"
    "consumers/oauth2/v2.0/authorize"
)
TOKEN_URL = (
    "https://login.microsoftonline.com/"
    "consumers/oauth2/v2.0/token"
)

_ALLOWED_RETURNED_SCOPES = {
    MICROSOFT_MAIL_READ_BASIC_SCOPE,
    "offline_access",
}


class MicrosoftOAuthError(RuntimeError):
    """Erro seguro no fluxo OAuth da Microsoft."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class MicrosoftOAuthConfig:
    client_id: str

    def __post_init__(self) -> None:
        if not self.client_id.strip():
            raise ValueError("client_id não pode ser vazio.")


class MicrosoftOAuthTransport(Protocol):
    """Contrato mínimo para POST de formulário no OAuth da Microsoft."""

    def post_form(
        self,
        url: str,
        *,
        data: Mapping[str, str],
        headers: Mapping[str, str],
    ) -> Mapping[str, Any]:
        ...

class UrllibMicrosoftOAuthTransport:
    """Transporte HTTP real para o endpoint de token da Microsoft."""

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
        if url != TOKEN_URL:
            raise MicrosoftOAuthError(
                "URL não permitida para o OAuth da Microsoft."
            )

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
            raise MicrosoftOAuthError(
                f"OAuth da Microsoft respondeu HTTP {error.code}.",
                status_code=error.code,
            ) from None
        except URLError:
            raise MicrosoftOAuthError(
                "Falha de rede ao falar com o OAuth da Microsoft."
            ) from None
        except TimeoutError:
            raise MicrosoftOAuthError(
                "Tempo esgotado ao falar com o OAuth da Microsoft."
            ) from None

        if len(payload) > self._max_response_bytes:
            raise MicrosoftOAuthError(
                "OAuth da Microsoft retornou resposta muito grande."
            )

        try:
            parsed = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise MicrosoftOAuthError(
                "OAuth da Microsoft retornou JSON inválido."
            ) from None

        if not isinstance(parsed, dict):
            raise MicrosoftOAuthError(
                "OAuth da Microsoft retornou formato inesperado."
            )

        return parsed


class MicrosoftOAuthClient:
    """Cliente OAuth público para conta pessoal da Microsoft."""

    def __init__(
        self,
        *,
        config: MicrosoftOAuthConfig,
        transport: MicrosoftOAuthTransport,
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
        _validate_localhost_redirect_uri(redirect_uri)

        if not state.strip():
            raise ValueError("state não pode ser vazio.")
        if not code_challenge.strip():
            raise ValueError("code_challenge não pode ser vazio.")

        params = {
            "client_id": self._config.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "response_mode": "query",
            "scope": MICROSOFT_OAUTH_SCOPE,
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
        _validate_localhost_redirect_uri(redirect_uri)

        if not code.strip():
            raise ValueError("code não pode ser vazio.")
        if not code_verifier.strip():
            raise ValueError("code_verifier não pode ser vazio.")

        data = self._transport.post_form(
            TOKEN_URL,
            data={
                "client_id": self._config.client_id,
                "code": code,
                "code_verifier": code_verifier,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "scope": MICROSOFT_OAUTH_SCOPE,
            },
            headers={"Accept": "application/json"},
        )

        tokens = self._parse_tokens(
            data,
            previous_refresh_token=None,
        )

        if tokens.refresh_token is None:
            raise MicrosoftOAuthError(
                "Microsoft não retornou refresh token. "
                "É necessário autorizar novamente."
            )

        return tokens

    def refresh_access_token(
        self,
        refresh_token: str,
    ) -> OAuthTokens:
        if not refresh_token.strip():
            raise ValueError("refresh_token não pode ser vazio.")

        data = self._transport.post_form(
            TOKEN_URL,
            data={
                "client_id": self._config.client_id,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "scope": MICROSOFT_OAUTH_SCOPE,
            },
            headers={"Accept": "application/json"},
        )

        return self._parse_tokens(
            data,
            previous_refresh_token=refresh_token,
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

        returned_scopes = set(scope.split())
        if (
            MICROSOFT_MAIL_READ_BASIC_SCOPE not in returned_scopes
            or not returned_scopes.issubset(_ALLOWED_RETURNED_SCOPES)
        ):
            raise MicrosoftOAuthError(
                "Microsoft retornou escopo diferente do permitido."
            )

        if token_type.lower() != "bearer":
            raise MicrosoftOAuthError(
                "Microsoft retornou tipo de token inesperado."
            )

        return OAuthTokens(
            access_token=access_token,
            refresh_token=refresh_token or previous_refresh_token,
            expires_at=int(self._clock()) + expires_in,
            scope=MICROSOFT_OAUTH_SCOPE,
            token_type="Bearer",
        )


def _validate_localhost_redirect_uri(redirect_uri: str) -> None:
    parsed = urlsplit(redirect_uri)

    if (
        parsed.scheme != "http"
        or parsed.hostname != "localhost"
        or parsed.port is None
        or parsed.path != "/oauth/callback"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise MicrosoftOAuthError(
            "URI de retorno OAuth precisa ser "
            "http://localhost:<porta>/oauth/callback."
        )


def _required_text(data: Mapping[str, Any], field_name: str) -> str:
    value = data.get(field_name)

    if not isinstance(value, str) or not value.strip():
        raise MicrosoftOAuthError(
            f"Resposta OAuth da Microsoft sem {field_name} válido."
        )

    return value.strip()


def _optional_text(
    data: Mapping[str, Any],
    field_name: str,
) -> str | None:
    value = data.get(field_name)

    if not isinstance(value, str) or not value.strip():
        return None

    return value.strip()


def _positive_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise MicrosoftOAuthError(
            "Resposta OAuth da Microsoft sem expires_in válido."
        )

    return value