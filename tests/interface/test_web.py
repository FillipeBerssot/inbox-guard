import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from inbox_guard.domain.analyzer import analyze_email_file
from inbox_guard.domain.review import SenderKey, group_summaries
from inbox_guard.domain.unsubscribe import UnsubscribeMethod
from inbox_guard.integrations.unsubscribe_executor import (
    ExecutionStatus,
    UnsubscribeExecutionResult,
)
from inbox_guard.interface.web import create_app
from inbox_guard.storage.decision_store import DecisionStore, ReviewDecision
from inbox_guard.storage.execution_store import ExecutionStore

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

class FakeOneClickTransport:
    def __init__(self, status_code: int = 204) -> None:
        self.status_code = status_code
        self.calls: list[str] = []

    def post(
        self,
        url: str,
        *,
        body: bytes,
        headers: dict[str, str],
    ) -> int:
        self.calls.append(url)
        return self.status_code

def make_execution_client(
    tmp_path: Path,
    *,
    latest_message_at: datetime | None = None,
    now: datetime | None = None,
    ) -> tuple[
    TestClient,
    DecisionStore,
    ExecutionStore,
    FakeOneClickTransport,
    ]:
    marketing = replace(
        analyze_email_file(
            FIXTURES_DIR / "marketing_one_click.eml"
        ),
        received_at=latest_message_at,
    )
    transactional = analyze_email_file(
        FIXTURES_DIR / "transactional_no_unsubscribe.eml"
    )
    groups = group_summaries(
        [transactional, marketing],
        account_id="offline",
    )
    database_path = tmp_path / "inbox-guard.db"
    decision_store = DecisionStore(database_path)
    execution_store = ExecutionStore(database_path)
    transport = FakeOneClickTransport()
    app = create_app(
        decision_store=decision_store,
        execution_store=execution_store,
        one_click_transport=transport,
        groups_provider=lambda: groups,
        csrf_token="token-de-teste",
        now_provider=(lambda: now) if now is not None else None,
    )
    client = TestClient(app, base_url="http://127.0.0.1")
    return client, decision_store, execution_store, transport


def _mark_marketing_for_unsubscribe(
    decision_store: DecisionStore,
) -> SenderKey:
    key = SenderKey(
        account_id="offline",
        sender_email="ofertas@loja.example",
        list_id="ofertas.loja.example",
    )
    decision_store.save_decision(
        key,
        ReviewDecision.UNSUBSCRIBE,
    )
    return key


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

def test_dashboard_lists_ready_unsubscribes_for_confirmation(
    tmp_path: Path,
) -> None:
    client, decision_store, _execution_store, transport = (
        make_execution_client(tmp_path)
    )
    _mark_marketing_for_unsubscribe(decision_store)

    response = client.get("/")

    assert "Prontos para executar (1)" in response.text
    assert "ofertas@loja.example" in response.text
    assert (
        "Confirmar e executar 1 descadastro(s)"
        in response.text
    )
    assert "ficticio-001" not in response.text
    assert transport.calls == []


def test_execute_selected_requires_csrf(tmp_path: Path) -> None:
    client, decision_store, _execution_store, transport = (
        make_execution_client(tmp_path)
    )
    _mark_marketing_for_unsubscribe(decision_store)

    response = client.post(
        "/unsubscribe/execute-selected",
        data={"csrf_token": "errado"},
        follow_redirects=False,
    )

    assert response.status_code == 403
    assert transport.calls == []


def test_execute_selected_runs_once_and_saves_result(
    tmp_path: Path,
) -> None:
    client, decision_store, execution_store, transport = (
        make_execution_client(tmp_path)
    )
    key = _mark_marketing_for_unsubscribe(decision_store)

    response = client.post(
        "/unsubscribe/execute-selected",
        data={"csrf_token": "token-de-teste"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert len(transport.calls) == 1
    stored = execution_store.get_execution(key)
    assert stored is not None
    assert stored.result.status is ExecutionStatus.ACCEPTED
    assert stored.result.status_code == 204

    dashboard = client.get("/")
    assert "Pedido de descadastro aceito" in dashboard.text
    assert "Prontos para executar (0)" in dashboard.text

    second = client.post(
        "/unsubscribe/execute-selected",
        data={"csrf_token": "token-de-teste"},
        follow_redirects=False,
    )

    assert second.status_code == 303
    assert len(transport.calls) == 1


def test_accepted_unsubscribe_is_not_ready_again(
    tmp_path: Path,
) -> None:
    client, decision_store, execution_store, transport = (
        make_execution_client(tmp_path)
    )
    key = _mark_marketing_for_unsubscribe(decision_store)
    execution_store.save_execution(
        key,
        method=UnsubscribeMethod.ONE_CLICK_POST,
        result=UnsubscribeExecutionResult(
            status=ExecutionStatus.ACCEPTED,
            status_code=200,
            reason="request_accepted",
        ),
    )

    response = client.get("/")

    assert "Prontos para executar (0)" in response.text
    assert "Pedido de descadastro aceito" in response.text
    assert transport.calls == []



@pytest.mark.parametrize(
    ("latest_offset", "now_offset", "expected_label"),
    [
        (
            timedelta(days=3),
            timedelta(days=3),
            "Monitorando retorno: ainda dentro da tolerância de 7 dias.",
        ),
        (
            timedelta(days=8),
            timedelta(days=8),
            "Remetente voltou após a tolerância de 7 dias.",
        ),
        (
            timedelta(days=-1),
            timedelta(days=8),
            "Nenhum retorno detectado após a tolerância de 7 dias.",
        ),
    ],
)
def test_dashboard_shows_unsubscribe_monitoring_status(
    tmp_path: Path,
    latest_offset: timedelta,
    now_offset: timedelta,
    expected_label: str,
) -> None:
    executed_at = datetime(2026, 12, 21, 12, tzinfo=UTC)
    client, decision_store, execution_store, transport = (
        make_execution_client(
            tmp_path,
            latest_message_at=executed_at + latest_offset,
            now=executed_at + now_offset,
        )
    )
    key = _mark_marketing_for_unsubscribe(decision_store)
    execution_store.save_execution(
        key,
        method=UnsubscribeMethod.ONE_CLICK_POST,
        result=UnsubscribeExecutionResult(
            status=ExecutionStatus.ACCEPTED,
            status_code=200,
            reason="request_accepted",
        ),
        executed_at=executed_at,
    )

    response = client.get("/")

    assert expected_label in response.text
    assert transport.calls == []