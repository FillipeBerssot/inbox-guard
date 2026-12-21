from inbox_guard.integrations.google_authorization import (
    GoogleAuthorizationError,
)
from inbox_guard.integrations.google_oauth import GoogleOAuthConfig
from inbox_guard.interface.google_setup import run_google_setup


class FakeCredentialStore:
    pass


class FakeOAuthClient:
    def __init__(self, *, config, transport) -> None:
        self.config = config
        self.transport = transport


class FakeCallbackReceiver:
    pass


def test_google_setup_prompts_secret_without_printing_it() -> None:
    answers = iter(["cliente-ficticio.apps.googleusercontent.com"])
    outputs = []
    captured = {}

    def fake_authorize(**kwargs):
        captured.update(kwargs)
        return object()

    result = run_google_setup(
        input_func=lambda prompt: next(answers),
        secret_prompt=lambda prompt: "segredo-ficticio",
        credential_store=FakeCredentialStore(),
        oauth_client_factory=FakeOAuthClient,
        oauth_transport=object(),
        callback_receiver_factory=FakeCallbackReceiver,
        authorize_func=fake_authorize,
        output_func=outputs.append,
    )

    assert result == 0
    assert captured["config"] == GoogleOAuthConfig(
        client_id="cliente-ficticio.apps.googleusercontent.com",
        client_secret="segredo-ficticio",
    )
    assert isinstance(captured["oauth_client"], FakeOAuthClient)
    assert isinstance(captured["callback_receiver"], FakeCallbackReceiver)
    assert "segredo-ficticio" not in "\n".join(outputs)
    assert any("conectada" in output.lower() for output in outputs)


def test_google_setup_rejects_empty_client_id() -> None:
    outputs = []

    result = run_google_setup(
        input_func=lambda prompt: "   ",
        secret_prompt=lambda prompt: "segredo-ficticio",
        credential_store=FakeCredentialStore(),
        oauth_client_factory=FakeOAuthClient,
        oauth_transport=object(),
        callback_receiver_factory=FakeCallbackReceiver,
        authorize_func=lambda **kwargs: object(),
        output_func=outputs.append,
    )

    assert result == 2
    assert any("Client ID" in output for output in outputs)
    assert "segredo-ficticio" not in "\n".join(outputs)


def test_google_setup_reports_authorization_error_safely() -> None:
    outputs = []

    def fail_authorize(**kwargs):
        raise GoogleAuthorizationError("Autorização cancelada.")

    result = run_google_setup(
        input_func=lambda prompt: "cliente-ficticio",
        secret_prompt=lambda prompt: "segredo-ficticio",
        credential_store=FakeCredentialStore(),
        oauth_client_factory=FakeOAuthClient,
        oauth_transport=object(),
        callback_receiver_factory=FakeCallbackReceiver,
        authorize_func=fail_authorize,
        output_func=outputs.append,
    )

    assert result == 2
    assert any("Autorização cancelada" in output for output in outputs)
    assert "segredo-ficticio" not in "\n".join(outputs)