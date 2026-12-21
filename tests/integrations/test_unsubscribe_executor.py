"""Testes do executor one-click sem rede real."""

import socket
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest

from inbox_guard.domain.unsubscribe import (
    UnsubscribeMethod,
    UnsubscribePlan,
)
from inbox_guard.integrations.unsubscribe_executor import (
    ExecutionStatus,
    UnsubscribeTransportError,
    UrllibOneClickTransport,
    execute_one_click,
)


class FakeTransport:
    def __init__(
        self,
        *,
        status_code: int = 200,
        error: UnsubscribeTransportError | None = None,
    ) -> None:
        self.status_code = status_code
        self.error = error
        self.calls: list[tuple[str, bytes, dict[str, str]]] = []

    def post(
        self,
        url: str,
        *,
        body: bytes,
        headers: dict[str, str],
    ) -> int:
        self.calls.append((url, body, headers))
        if self.error is not None:
            raise self.error
        return self.status_code


def _plan(
    *,
    method: UnsubscribeMethod = UnsubscribeMethod.ONE_CLICK_POST,
    target: str | None = (
        "https://descadastro.example.net/unsubscribe"
        "?token=ficticio-001"
    ),
) -> UnsubscribePlan:
    return UnsubscribePlan(
        method=method,
        target=target,
        reason="one_click_available",
    )


def test_execute_one_click_posts_official_body() -> None:
    transport = FakeTransport(status_code=204)

    result = execute_one_click(_plan(), transport=transport)

    assert result.status is ExecutionStatus.ACCEPTED
    assert result.status_code == 204
    assert result.reason == "request_accepted"
    assert transport.calls == [
        (
            "https://descadastro.example.net/unsubscribe"
            "?token=ficticio-001",
            b"List-Unsubscribe=One-Click",
            {
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "InboxGuard/0.1",
            },
        )
    ]


def test_execute_one_click_rejects_manual_plan() -> None:
    transport = FakeTransport()

    result = execute_one_click(
        _plan(method=UnsubscribeMethod.MANUAL_WEB),
        transport=transport,
    )

    assert result.status is ExecutionStatus.NOT_EXECUTABLE
    assert result.reason == "not_one_click"
    assert transport.calls == []


def test_execute_one_click_rejects_private_address() -> None:
    transport = FakeTransport()

    result = execute_one_click(
        _plan(target="https://192.168.1.1/unsubscribe?token=x"),
        transport=transport,
    )

    assert result.status is ExecutionStatus.NOT_EXECUTABLE
    assert result.reason == "unsafe_target"
    assert transport.calls == []


def test_execute_one_click_reports_http_failure() -> None:
    transport = FakeTransport(status_code=500)

    result = execute_one_click(_plan(), transport=transport)

    assert result.status is ExecutionStatus.FAILED
    assert result.status_code == 500
    assert result.reason == "http_error"


def test_execute_one_click_reports_redirect_as_failure() -> None:
    transport = FakeTransport(status_code=302)

    result = execute_one_click(_plan(), transport=transport)

    assert result.status is ExecutionStatus.FAILED
    assert result.status_code == 302
    assert result.reason == "redirect_not_allowed"


def test_execute_one_click_reports_network_failure() -> None:
    transport = FakeTransport(
        error=UnsubscribeTransportError("network_error")
    )

    result = execute_one_click(_plan(), transport=transport)

    assert result.status is ExecutionStatus.FAILED
    assert result.status_code is None
    assert result.reason == "network_error"

class FakeResponse:
    def __init__(self, status: int = 204) -> None:
        self.status = status
        self.read_sizes: list[int] = []

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        return b""


def _resolver_for(address: str):
    def resolver(host, port, *, type):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                (address, port),
            )
        ]

    return resolver


def test_urllib_transport_posts_without_following_redirect() -> None:
    calls = []
    response = FakeResponse(status=204)

    def opener(request, *, timeout):
        calls.append((request, timeout))
        return response

    transport = UrllibOneClickTransport(
        opener=opener,
        resolver=_resolver_for("93.184.216.34"),
        timeout_seconds=7,
        max_response_bytes=1024,
    )

    status = transport.post(
        "https://descadastro.example.net/unsubscribe?token=x",
        body=b"List-Unsubscribe=One-Click",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "InboxGuard/0.1",
        },
    )

    request, timeout = calls[0]
    assert status == 204
    assert timeout == 7
    assert request.get_method() == "POST"
    assert request.data == b"List-Unsubscribe=One-Click"
    assert request.get_header("Content-type") == (
        "application/x-www-form-urlencoded"
    )
    assert request.get_header("Authorization") is None
    assert request.get_header("Cookie") is None
    assert response.read_sizes == [1025]


def test_urllib_transport_rejects_domain_resolving_to_private_ip():
    calls = []

    def opener(request, *, timeout):
        calls.append(request)
        return FakeResponse()

    transport = UrllibOneClickTransport(
        opener=opener,
        resolver=_resolver_for("192.168.1.10"),
    )

    with pytest.raises(UnsubscribeTransportError) as error:
        transport.post(
            "https://descadastro.example.net/unsubscribe?token=x",
            body=b"List-Unsubscribe=One-Click",
            headers={},
        )

    assert error.value.reason == "unsafe_target"
    assert calls == []


def test_urllib_transport_returns_redirect_status() -> None:
    def opener(request, *, timeout):
        raise HTTPError(
            request.full_url,
            302,
            "Found",
            hdrs=None,
            fp=BytesIO(b"redirect"),
        )

    transport = UrllibOneClickTransport(
        opener=opener,
        resolver=_resolver_for("93.184.216.34"),
    )

    status = transport.post(
        "https://descadastro.example.net/unsubscribe?token=x",
        body=b"List-Unsubscribe=One-Click",
        headers={},
    )

    assert status == 302


def test_urllib_transport_hides_network_error_details() -> None:
    def opener(request, *, timeout):
        raise URLError("token=ficticio-001")

    transport = UrllibOneClickTransport(
        opener=opener,
        resolver=_resolver_for("93.184.216.34"),
    )

    with pytest.raises(UnsubscribeTransportError) as error:
        transport.post(
            "https://descadastro.example.net/unsubscribe"
            "?token=ficticio-001",
            body=b"List-Unsubscribe=One-Click",
            headers={},
        )

    assert error.value.reason == "network_error"
    assert "ficticio-001" not in str(error.value)