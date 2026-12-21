from pathlib import Path

from fastapi.testclient import TestClient

from inbox_guard.demo.demo_data import demo_groups
from inbox_guard.domain.classification import EmailCategory
from inbox_guard.interface.server import HOST, PORT, create_demo_app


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