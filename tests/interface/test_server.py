from pathlib import Path

from fastapi.testclient import TestClient

from inbox_guard.demo.demo_data import demo_groups
from inbox_guard.domain.classification import EmailCategory
from inbox_guard.domain.review import SenderKey
from inbox_guard.interface.server import (
    DEFAULT_GMAIL_DATABASE_PATH,
    HOST,
    PORT,
    create_demo_app,
    create_gmail_app,
)
from inbox_guard.storage.decision_store import (
    DecisionStore,
    ReviewDecision,
)


def test_demo_groups_cover_the_three_categories() -> None:
    groups = demo_groups()

    assert {group.category for group in groups} == {
        EmailCategory.MARKETING,
        EmailCategory.TRANSACTIONAL_OR_UNKNOWN,
        EmailCategory.SUSPICIOUS,
    }
    assert all(
        group.key.account_id == "demonstracao"
        for group in groups
    )


def test_demo_app_shows_fictional_queue(tmp_path: Path) -> None:
    app = create_demo_app(tmp_path / "decisions.db")
    client = TestClient(app, base_url="http://127.0.0.1")

    response = client.get("/")

    assert response.status_code == 200
    assert "Loja Exemplo" in response.text
    assert "Suspeito" in response.text
    assert "token-ficticio" not in response.text


def test_server_binds_only_to_loopback() -> None:
    assert HOST == "127.0.0.1"
    assert PORT == 8765



def test_gmail_app_caches_groups_between_requests(tmp_path: Path) -> None:
    calls = []

    def groups_provider():
        calls.append(True)
        return demo_groups()

    app = create_gmail_app(
        tmp_path / "gmail-decisions.db",
        groups_provider=groups_provider,
    )
    client = TestClient(app, base_url="http://127.0.0.1")

    first_response = client.get("/")
    second_response = client.get("/")

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert "Loja Exemplo" in second_response.text
    assert calls == [True]


def test_gmail_database_is_separate_from_demo() -> None:
    assert DEFAULT_GMAIL_DATABASE_PATH == Path("data/inbox-guard.db")

class FakeOneClickTransport:
    def post(
        self,
        url: str,
        *,
        body: bytes,
        headers: dict[str, str],
    ) -> int:
        return 204


def _mark_demo_marketing(database_path: Path) -> None:
    DecisionStore(database_path).save_decision(
        SenderKey(
            account_id="demonstracao",
            sender_email="ofertas@loja.example",
            list_id="ofertas.loja.example",
        ),
        ReviewDecision.UNSUBSCRIBE,
    )


def test_demo_app_keeps_execution_disabled(tmp_path: Path) -> None:
    database_path = tmp_path / "demo.db"
    _mark_demo_marketing(database_path)
    client = TestClient(
        create_demo_app(database_path),
        base_url="http://127.0.0.1",
    )

    response = client.get("/")

    assert "Prontos para executar (1)" in response.text
    assert "A execução está desativada neste modo." in response.text
    assert "Confirmar e executar" not in response.text


def test_gmail_app_enables_execution(tmp_path: Path) -> None:
    database_path = tmp_path / "gmail.db"
    _mark_demo_marketing(database_path)
    client = TestClient(
        create_gmail_app(
            database_path,
            groups_provider=demo_groups,
            one_click_transport=FakeOneClickTransport(),
        ),
        base_url="http://127.0.0.1",
    )

    response = client.get("/")

    assert "Prontos para executar (1)" in response.text
    assert "Confirmar e executar 1 descadastro(s)" in response.text
    assert "A execução está desativada neste modo." not in response.text