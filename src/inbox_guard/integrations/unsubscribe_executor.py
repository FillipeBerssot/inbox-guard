"""Execução segura de descadastro one-click."""

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)

from inbox_guard.domain.unsubscribe import (
    UnsubscribeMethod,
    UnsubscribePlan,
)

ONE_CLICK_BODY = b"List-Unsubscribe=One-Click"


class ExecutionStatus(StrEnum):
    ACCEPTED = "accepted"
    FAILED = "failed"
    NOT_EXECUTABLE = "not_executable"


@dataclass(frozen=True, slots=True)
class UnsubscribeExecutionResult:
    status: ExecutionStatus
    status_code: int | None
    reason: str


class UnsubscribeTransportError(RuntimeError):
    """Erro seguro do transporte, sem URL nem token."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class OneClickTransport(Protocol):
    def post(
        self,
        url: str,
        *,
        body: bytes,
        headers: dict[str, str],
    ) -> int:
        """Envia o POST e devolve somente o código HTTP."""
        ...

class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class UrllibOneClickTransport:
    """Transporte HTTPS sem cookies, login ou redirect."""

    def __init__(
        self,
        *,
        opener: Callable[..., Any] | None = None,
        resolver: Callable[..., list[tuple[Any, ...]]] = (
            socket.getaddrinfo
        ),
        timeout_seconds: float = 15,
        max_response_bytes: int = 65_536,
    ) -> None:
        if timeout_seconds <= 0 or max_response_bytes <= 0:
            raise ValueError(
                "Timeout e limite de resposta devem ser positivos."
            )
        self._opener = opener or build_opener(
            _NoRedirectHandler()
        ).open
        self._resolver = resolver
        self._timeout_seconds = timeout_seconds
        self._max_response_bytes = max_response_bytes

    def post(
        self,
        url: str,
        *,
        body: bytes,
        headers: dict[str, str],
    ) -> int:
        self._validate_public_dns(url)
        request = Request(
            url,
            data=body,
            headers=headers,
            method="POST",
        )

        try:
            with self._opener(
                request,
                timeout=self._timeout_seconds,
            ) as response:
                response.read(self._max_response_bytes + 1)
                return int(response.status)
        except HTTPError as error:
            error.read(self._max_response_bytes + 1)
            return int(error.code)
        except TimeoutError:
            raise UnsubscribeTransportError("timeout") from None
        except URLError:
            raise UnsubscribeTransportError(
                "network_error"
            ) from None

    def _validate_public_dns(self, url: str) -> None:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").lower()
        port = parsed.port or 443

        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None

        if address is not None:
            if not address.is_global:
                raise UnsubscribeTransportError("unsafe_target")
            return

        try:
            results = self._resolver(
                hostname,
                port,
                type=socket.SOCK_STREAM,
            )
        except OSError:
            raise UnsubscribeTransportError("dns_error") from None

        if not results:
            raise UnsubscribeTransportError("dns_error")

        for result in results:
            sockaddr = result[4]
            resolved = ipaddress.ip_address(sockaddr[0])
            if not resolved.is_global:
                raise UnsubscribeTransportError("unsafe_target")


def execute_one_click(
    plan: UnsubscribePlan,
    *,
    transport: OneClickTransport,
) -> UnsubscribeExecutionResult:
    """Executa somente um plano one-click já aprovado."""
    if plan.method is not UnsubscribeMethod.ONE_CLICK_POST:
        return UnsubscribeExecutionResult(
            status=ExecutionStatus.NOT_EXECUTABLE,
            status_code=None,
            reason="not_one_click",
        )

    if not plan.target or not _is_safe_target(plan.target):
        return UnsubscribeExecutionResult(
            status=ExecutionStatus.NOT_EXECUTABLE,
            status_code=None,
            reason="unsafe_target",
        )

    try:
        status_code = transport.post(
            plan.target,
            body=ONE_CLICK_BODY,
            headers={
                "Content-Type": (
                    "application/x-www-form-urlencoded"
                ),
                "User-Agent": "InboxGuard/0.1",
            },
        )
    except UnsubscribeTransportError as error:
        return UnsubscribeExecutionResult(
            status=ExecutionStatus.FAILED,
            status_code=None,
            reason=error.reason,
        )

    if 200 <= status_code < 300:
        return UnsubscribeExecutionResult(
            status=ExecutionStatus.ACCEPTED,
            status_code=status_code,
            reason="request_accepted",
        )

    if 300 <= status_code < 400:
        return UnsubscribeExecutionResult(
            status=ExecutionStatus.FAILED,
            status_code=status_code,
            reason="redirect_not_allowed",
        )

    return UnsubscribeExecutionResult(
        status=ExecutionStatus.FAILED,
        status_code=status_code,
        reason="http_error",
    )


def _is_safe_target(url: str) -> bool:
    parsed = urlsplit(url)
    hostname = (parsed.hostname or "").lower()

    if parsed.scheme.lower() != "https":
        return False
    if not hostname or parsed.username or parsed.password:
        return False
    if hostname == "localhost" or hostname.endswith(".local"):
        return False

    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return True

    return address.is_global