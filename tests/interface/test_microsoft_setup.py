"""Testes do comando local para conectar a Microsoft."""

from inbox_guard.integrations.microsoft_authorization import (
    MicrosoftAuthorizationError,
)
from inbox_guard.integrations.microsoft_oauth import (
    MicrosoftOAuthConfig,
)
from inbox_guard.interface.microsoft_setup import (
    run_microsoft_setup,
)


class FakeCredentialStore:
    pass


class FakeOAuthClient:
    def __init__(self, *, config, transport) -> None:
        self.config = config
        self.transport = transport


class FakeCallbackReceiver:
    pass


def test_microsoft_setup_asks_only_for_client_id() -> None:
    prompts = []
    outputs = []
    captured = {}

    def fake_input(prompt: str) -> str:
        prompts.append(prompt)
        return "cliente-microsoft-ficticio"

    def fake_authorize(**kwargs):
        captured.update(kwargs)
        return object()

    result = run_microsoft_setup(
        input_func=fake_input,
        credential_store=FakeCredentialStore(),
        oauth_client_factory=FakeOAuthClient,
        oauth_transport=object(),
        callback_receiver_factory=FakeCallbackReceiver,
        authorize_func=fake_authorize,
        output_func=outputs.append,
    )

    assert result == 0
    assert prompts == ["Client ID da Microsoft: "]
    assert captured["config"] == MicrosoftOAuthConfig(
        client_id="cliente-microsoft-ficticio"
    )
    assert isinstance(captured["oauth_client"], FakeOAuthClient)
    assert isinstance(
        captured["callback_receiver"],
        FakeCallbackReceiver,
    )
    assert any("conectada" in output.lower() for output in outputs)
    assert "cliente-microsoft-ficticio" not in "\n".join(outputs)


def test_microsoft_setup_rejects_empty_client_id() -> None:
    outputs = []

    result = run_microsoft_setup(
        input_func=lambda prompt: "   ",
        credential_store=FakeCredentialStore(),
        oauth_client_factory=FakeOAuthClient,
        oauth_transport=object(),
        callback_receiver_factory=FakeCallbackReceiver,
        authorize_func=lambda **kwargs: object(),
        output_func=outputs.append,
    )

    assert result == 2
    assert any("Client ID" in output for output in outputs)


def test_microsoft_setup_reports_authorization_error() -> None:
    outputs = []

    def fail_authorize(**kwargs):
        raise MicrosoftAuthorizationError("Autorização cancelada.")

    result = run_microsoft_setup(
        input_func=lambda prompt: "cliente-ficticio",
        credential_store=FakeCredentialStore(),
        oauth_client_factory=FakeOAuthClient,
        oauth_transport=object(),
        callback_receiver_factory=FakeCallbackReceiver,
        authorize_func=fail_authorize,
        output_func=outputs.append,
    )

    assert result == 2
    assert any(
        "Autorização cancelada" in output for output in outputs
    )