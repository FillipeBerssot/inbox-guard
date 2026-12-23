"""Painel web local para revisão manual de remetentes."""

import secrets
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import Environment

from inbox_guard.domain.classification import EmailCategory
from inbox_guard.domain.monitoring import (
    UnsubscribeMonitoringStatus,
    evaluate_unsubscribe_monitoring,
)
from inbox_guard.domain.queue import ReviewItem, build_review_queue
from inbox_guard.domain.review import SenderGroup, SenderKey
from inbox_guard.domain.unsubscribe import (
    UnsubscribeMethod,
    UnsubscribePlan,
    plan_unsubscribe,
)
from inbox_guard.integrations.unsubscribe_executor import (
    ExecutionStatus,
    OneClickTransport,
    execute_one_click,
)
from inbox_guard.storage.decision_store import (
    DecisionStore,
    ReviewDecision,
)
from inbox_guard.storage.execution_store import (
    ExecutionStore,
    StoredExecution,
)

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

ACCOUNT_LABELS = {
    "gmail": "Gmail",
    "outlook": "Outlook/Hotmail",
    "demonstracao": "Demonstração",
}

CATEGORY_LABELS = {
    EmailCategory.MARKETING: "Marketing",
    EmailCategory.TRANSACTIONAL_OR_UNKNOWN: (
        "Transacional ou desconhecido"
    ),
    EmailCategory.SUSPICIOUS: "Suspeito",
}

DECISION_LABELS = {
    ReviewDecision.PENDING: "Pendente",
    ReviewDecision.KEEP: "Manter",
    ReviewDecision.UNSUBSCRIBE: "Marcar para descadastrar",
    ReviewDecision.BLOCK: "Marcar para bloquear",
    ReviewDecision.IGNORE: "Ignorar por enquanto",
}

WARNING_LABELS = {
    "authentication_failed": "Autenticação falhou",
    "insecure_unsubscribe_url": "URL de descadastro insegura",
    "unsubscribe_domain_mismatch": (
        "Domínio de descadastro diferente"
    ),
}

UNSUBSCRIBE_METHOD_LABELS = {
    UnsubscribeMethod.ONE_CLICK_POST: "Automático one-click",
    UnsubscribeMethod.MANUAL_WEB: "Manual pela web",
    UnsubscribeMethod.MANUAL_MAILTO: "Manual por e-mail",
    UnsubscribeMethod.BLOCKED_SUSPICIOUS: "Bloqueado por suspeita",
    UnsubscribeMethod.UNAVAILABLE: (
        "Sem mecanismo de descadastro"
    ),
}

EXECUTION_REASON_LABELS = {
    "request_accepted": "pedido aceito pelo servidor",
    "http_error": "erro HTTP",
    "redirect_not_allowed": "redirect não permitido",
    "network_error": "erro de rede",
    "dns_error": "erro de DNS",
    "timeout": "tempo esgotado",
    "unsafe_target": "destino inseguro",
    "not_one_click": "não é one-click",
}

MONITORING_LABELS = {
    UnsubscribeMonitoringStatus.WAITING: (
        "Monitorando retorno: ainda dentro da tolerância de 7 dias."
    ),
    UnsubscribeMonitoringStatus.RETURNED: (
        "Remetente voltou após a tolerância de 7 dias."
    ),
    UnsubscribeMonitoringStatus.NO_RETURN_DETECTED: (
        "Nenhum retorno detectado após a tolerância de 7 dias."
    ),
}

DASHBOARD_TEMPLATE = """
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Inbox Guard</title>
  <style>
    body {
      font-family: system-ui, sans-serif;
      margin: 2rem auto;
      max-width: 960px;
      padding: 0 1rem;
      line-height: 1.45;
    }
    .card {
      border: 1px solid #ccc;
      border-radius: 12px;
      padding: 1rem;
      margin: 1rem 0;
    }
    .meta { color: #555; }
    .warnings { color: #8a1f11; }
    .actions {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      margin-top: 1rem;
    }
    button {
      border: 1px solid #888;
      border-radius: 999px;
      background: white;
      padding: 0.45rem 0.8rem;
      cursor: pointer;
    }
    button.current {
      background: #222;
      color: white;
    }
  </style>
</head>
<body>
  <h1>Inbox Guard</h1>
  <p>
    Revise cada remetente e escolha manualmente o que fazer.
    Marcar para descadastrar apenas registra sua decisão.
    A execução one-click só acontece depois da confirmação abaixo.
  </p>

  <section class="card">
    <h2>Resumo dos métodos de descadastro</h2>
    <ul>
      {% for label, count in method_summary %}
        <li>{{ label }}: {{ count }}</li>
      {% endfor %}
    </ul>
  </section>

  <section class="card">
    <h2>Prontos para executar ({{ ready_items|length }})</h2>

    {% if ready_items %}
      <p>
        Confira a lista. Ao confirmar, o Inbox Guard enviará
        o pedido oficial one-click somente para estes remetentes.
      </p>
      <ul>
        {% for item in ready_items %}
          <li>
            {{ item.account_label }} — {{ item.sender_name or item.sender_email }}
            — {{ item.sender_email }}
            {% if item.list_id %}
              — lista {{ item.list_id }}
            {% endif %}
          </li>
        {% endfor %}
      </ul>

      {% if execution_enabled %}
        <form method="post"
              action="/unsubscribe/execute-selected">
          <input type="hidden" name="csrf_token"
                 value="{{ csrf_token }}">
          <button type="submit">
            Confirmar e executar {{ ready_items|length }} descadastro(s)
          </button>
        </form>
      {% else %}
        <p>A execução está desativada neste modo.</p>
      {% endif %}
    {% else %}
      <p>Nenhum descadastro one-click aguardando confirmação.</p>
    {% endif %}
  </section>

  {% if not items %}
    <p>Nenhum remetente para revisar.</p>
  {% endif %}

  {% for item in items %}
    <section class="card">
      <h2>{{ item.sender_name or item.sender_email }}</h2>
      <p class="meta">
        Conta: {{ item.account_label }}
        · {{ item.sender_email }}
        · {{ item.category_label }}
        · {{ item.message_count }} mensagem(ns)
        · decisão atual: {{ item.decision_label }}
      </p>

      {% if item.list_id %}
        <p class="meta">Lista: {{ item.list_id }}</p>
      {% endif %}

      <p>
        Método de descadastro: {{ item.unsubscribe_method_label }}
      </p>

      {% if item.execution_label %}
        <p><strong>{{ item.execution_label }}</strong></p>
      {% endif %}

      {% if item.monitoring_label %}
        <p><strong>{{ item.monitoring_label }}</strong></p>
      {% endif %}

      {% if item.warnings %}
        <div class="warnings">
          <strong>Alertas:</strong>
          <ul>
            {% for warning in item.warnings %}
              <li>{{ warning }}</li>
            {% endfor %}
          </ul>
        </div>
      {% endif %}

      <strong>Assuntos recentes</strong>
      <ul>
        {% for subject in item.subjects %}
          <li>{{ subject }}</li>
        {% endfor %}
      </ul>

      <div class="actions">
        {% for decision in decisions %}
          <form method="post" action="/decisions">
            <input type="hidden" name="account_id"
                   value="{{ item.account_id }}">
            <input type="hidden" name="sender_email"
                   value="{{ item.sender_email }}">
            <input type="hidden" name="list_id"
                   value="{{ item.list_id or '' }}">
            <input type="hidden" name="decision"
                   value="{{ decision.value }}">
            <input type="hidden" name="csrf_token"
                   value="{{ csrf_token }}">
            <button type="submit"
                    class="{{ 'current' if decision == item.decision else '' }}">
              {{ decision_labels[decision] }}
            </button>
          </form>
        {% endfor %}
      </div>
    </section>
  {% endfor %}
</body>
</html>
"""


def create_app(
    *,
    decision_store: DecisionStore,
    groups_provider: Callable[[], Iterable[SenderGroup]],
    execution_store: ExecutionStore | None = None,
    one_click_transport: OneClickTransport | None = None,
    csrf_token: str | None = None,
    now_provider: Callable[[], datetime] | None = None,
) -> FastAPI:
    """Cria o aplicativo web local do Inbox Guard."""
    app = FastAPI(
        title="Inbox Guard",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    expected_csrf_token = csrf_token or secrets.token_urlsafe(32)
    current_time_provider = now_provider or (
        lambda: datetime.now(UTC)
    )
    template = Environment(autoescape=True).from_string(
        DASHBOARD_TEMPLATE
    )

    @app.middleware("http")
    async def local_security(request: Request, call_next):
        host = request.headers.get("host", "").lower()
        hostname = host.rsplit(":", 1)[0].strip("[]")

        if hostname not in ALLOWED_HOSTS:
            response: Response = Response(
                "Host não permitido.",
                status_code=400,
            )
        else:
            response = await call_next(request)

        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; "
            "style-src 'unsafe-inline'; "
            "form-action 'self'; "
            "base-uri 'none'; "
            "frame-ancestors 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", response_class=HTMLResponse)
    def dashboard() -> HTMLResponse:
        queue = build_review_queue(
            groups_provider(),
            decision_store.list_decisions(),
        )
        executions = (
            execution_store.list_executions()
            if execution_store is not None
            else {}
        )
        now = current_time_provider()
        ready = _ready_items(queue, executions)
        html = template.render(
            items=[
                _item_view(
                    item,
                    executions.get(item.group.key),
                    now=now,
                )
                for item in queue
            ],
            ready_items=[
                _item_view(
                    item,
                    executions.get(item.group.key),
                    now=now,
                )
                for item, _plan in ready
            ],
            execution_enabled=(
                execution_store is not None
                and one_click_transport is not None
            ),
            method_summary=_method_summary(queue),
            decisions=list(ReviewDecision),
            decision_labels=DECISION_LABELS,
            csrf_token=expected_csrf_token,
        )
        return HTMLResponse(html)

    @app.post("/decisions")
    def save_decision(
        account_id: Annotated[str, Form()],
        sender_email: Annotated[str, Form()],
        decision: Annotated[str, Form()],
        csrf_token_value: Annotated[str, Form(alias="csrf_token")],
        list_id: Annotated[str, Form()] = "",
    ) -> RedirectResponse:
        if not secrets.compare_digest(
            csrf_token_value,
            expected_csrf_token,
        ):
            raise HTTPException(
                status_code=403,
                detail="Token CSRF inválido.",
            )

        try:
            parsed_decision = ReviewDecision(decision)
        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail="Decisão inválida.",
            ) from error

        key = SenderKey(
            account_id=account_id,
            sender_email=sender_email,
            list_id=list_id or None,
        )

        try:
            decision_store.save_decision(key, parsed_decision)
        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail=str(error),
            ) from error

        return RedirectResponse(url="/", status_code=303)

    @app.post("/unsubscribe/execute-selected")
    def execute_selected(
        csrf_token_value: Annotated[
            str,
            Form(alias="csrf_token"),
        ],
    ) -> RedirectResponse:
        if not secrets.compare_digest(
            csrf_token_value,
            expected_csrf_token,
        ):
            raise HTTPException(
                status_code=403,
                detail="Token CSRF inválido.",
            )

        if execution_store is None or one_click_transport is None:
            raise HTTPException(
                status_code=503,
                detail="Execução desativada neste modo.",
            )

        queue = build_review_queue(
            groups_provider(),
            decision_store.list_decisions(),
        )
        executions = execution_store.list_executions()

        for item, plan in _ready_items(queue, executions):
            result = execute_one_click(
                plan,
                transport=one_click_transport,
            )
            execution_store.save_execution(
                item.group.key,
                method=plan.method,
                result=result,
            )

        return RedirectResponse(url="/", status_code=303)

    return app


def _ready_items(
    queue: Iterable[ReviewItem],
    executions: dict[SenderKey, StoredExecution],
) -> list[tuple[ReviewItem, UnsubscribePlan]]:
    """Seleciona somente one-click marcados e ainda não aceitos."""
    ready: list[tuple[ReviewItem, UnsubscribePlan]] = []

    for item in queue:
        if item.decision is not ReviewDecision.UNSUBSCRIBE:
            continue

        plan = plan_unsubscribe(item.group)
        if plan.method is not UnsubscribeMethod.ONE_CLICK_POST:
            continue

        execution = executions.get(item.group.key)
        if (
            execution is not None
            and execution.result.status is ExecutionStatus.ACCEPTED
        ):
            continue

        ready.append((item, plan))

    return ready


def _execution_label(
    execution: StoredExecution | None,
) -> str | None:
    if execution is None:
        return None

    result = execution.result
    reason = EXECUTION_REASON_LABELS.get(
        result.reason,
        result.reason,
    )
    code = (
        f" (HTTP {result.status_code})"
        if result.status_code is not None
        else ""
    )

    if result.status is ExecutionStatus.ACCEPTED:
        return f"Pedido de descadastro aceito{code}."

    if result.status is ExecutionStatus.FAILED:
        return f"Última tentativa falhou: {reason}{code}."

    return f"Descadastro não executável: {reason}{code}."


def _monitoring_label(
    group: SenderGroup,
    execution: StoredExecution | None,
    now: datetime | None,
) -> str | None:
    if (
        execution is None
        or execution.result.status is not ExecutionStatus.ACCEPTED
    ):
        return None

    status = evaluate_unsubscribe_monitoring(
        latest_message_at=group.latest_message_at,
        executed_at=execution.executed_at,
        now=now or datetime.now(UTC),
    )
    return MONITORING_LABELS[status]


def _method_summary(
    queue: Iterable[ReviewItem],
) -> list[tuple[str, int]]:
    """Conta quantos grupos usam cada método de descadastro."""
    counts = Counter(
        plan_unsubscribe(item.group).method for item in queue
    )
    return [
        (label, counts[method])
        for method, label in UNSUBSCRIBE_METHOD_LABELS.items()
    ]


def _item_view(
    item: ReviewItem,
    execution: StoredExecution | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, object]:
    """Prepara os dados de um item para o template."""
    group = item.group
    representative = group.representative_summary
    unsubscribe_plan = plan_unsubscribe(group)

    return {
        "account_id": group.key.account_id,
        "account_label": ACCOUNT_LABELS.get(
            group.key.account_id,
            group.key.account_id,
        ),
        "sender_name": group.sender_name,
        "sender_email": group.key.sender_email,
        "list_id": group.key.list_id,
        "category_label": CATEGORY_LABELS[group.category],
        "message_count": group.message_count,
        "subjects": group.subjects,
        "decision": item.decision,
        "decision_label": DECISION_LABELS[item.decision],
        "unsubscribe_method_label": UNSUBSCRIBE_METHOD_LABELS[
            unsubscribe_plan.method
        ],
        "execution_label": _execution_label(execution),
        "monitoring_label": _monitoring_label(
            group,
            execution,
            now,
        ),
        "warnings": [
            WARNING_LABELS.get(warning, warning)
            for warning in representative.warnings
        ],
    }