import re
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.domain.review import group_summaries
from inbox_guard.interface.web import create_app
from inbox_guard.storage.decision_store import DecisionStore, ReviewDecision

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def make_client(tmp_path: Path) -> tuple[TestClient, DecisionStore]:
    marketing = replace(
        analyze_email_file(FIXTURES_DIR / "marketing_one_click.eml"),
        sender_name="<script>alert('xss')</script>",
    )
    transactional = analyze_email_file(
        FIXTURES_DIR / "transactional_no_unsubscribe.eml"
    )
    groups = group_summaries(
        [transactional, marketing],
        account_id="offline",
    )
    store = DecisionStore(tmp_path / "decisions.db")
    app = create_app(
        decision_store=store,
        groups_provider=lambda: groups,
        csrf_token="token-de-teste",
    )
    client = TestClient(app, base_url="http://127.0.0.1")
    return client, store


def test_dashboard_shows_queue_without_token_or_raw_html(
    tmp_path: Path,
) -> None:
    client, _store = make_client(tmp_path)

    response = client.get("/")

    assert response.status_code == 200
    assert "Inbox Guard" in response.text
    assert "ofertas@loja.example" in response.text
    assert "pedidos@loja.example" in response.text
    assert "Marketing" in response.text
    assert "Transacional ou desconhecido" in response.text
    assert "Marcar para descadastrar" in response.text
    assert "Método de descadastro: Automático one-click" in response.text
    assert (
        "Método de descadastro: Sem mecanismo de descadastro"
        in response.text
    )
    assert "ficticio-001" not in response.text
    assert "<script>alert" not in response.text
    assert "&lt;script&gt;" in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in response.headers[
        "content-security-policy"
    ]
    assert "Automático one-click: 1" in response.text
    assert "Manual pela web: 0" in response.text
    assert "Manual por e-mail: 0" in response.text
    assert "Bloqueado por suspeita: 0" in response.text
    assert "Sem mecanismo de descadastro: 1" in response.text


def test_dashboard_rejects_unknown_host(tmp_path: Path) -> None:
    client, _store = make_client(tmp_path)

    response = client.get(
        "/",
        headers={"host": "evil.example"},
    )

    assert response.status_code == 400


def test_decision_requires_valid_csrf_token(tmp_path: Path) -> None:
    client, store = make_client(tmp_path)
    form = {
        "account_id": "offline",
        "sender_email": "ofertas@loja.example",
        "list_id": "ofertas.loja.example",
        "decision": "unsubscribe",
        "csrf_token": "errado",
    }

    response = client.post(
        "/decisions",
        data=form,
        follow_redirects=False,
    )

    assert response.status_code == 403
    key = next(
        key
        for key in store.list_decisions()
        if key.sender_email == "ofertas@loja.example"
    ) if store.list_decisions() else None
    assert key is None


def test_decision_is_saved_with_valid_csrf_token(
    tmp_path: Path,
) -> None:
    client, store = make_client(tmp_path)

    dashboard = client.get("/")
    match = re.search(
        r'name="csrf_token"\s+value="([^"]+)"',
        dashboard.text,
    )
    assert match is not None

    response = client.post(
        "/decisions",
        data={
            "account_id": "offline",
            "sender_email": "ofertas@loja.example",
            "list_id": "ofertas.loja.example",
            "decision": "unsubscribe",
            "csrf_token": match.group(1),
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/"

    decisions = store.list_decisions()
    assert len(decisions) == 1
    assert list(decisions.values()) == [ReviewDecision.UNSUBSCRIBE]



def test_decision_without_list_id_is_saved(tmp_path: Path) -> None:
    client, store = make_client(tmp_path)

    response = client.post(
        "/decisions",
        data={
            "account_id": "offline",
            "sender_email": "pedidos@loja.example",
            "list_id": "",
            "decision": "keep",
            "csrf_token": "token-de-teste",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    decisions = store.list_decisions()
    assert len(decisions) == 1
    key, decision = next(iter(decisions.items()))
    assert key.sender_email == "pedidos@loja.example"
    assert key.list_id is None
    assert decision is ReviewDecision.KEEP