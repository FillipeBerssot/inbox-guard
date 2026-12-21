"""Painel web local para revisão manual de remetentes."""

import secrets
from collections import Counter
from collections.abc import Callable, Iterable
from typing import Annotated

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import Environment

from inbox_guard.domain.classification import EmailCategory
from inbox_guard.domain.queue import ReviewItem, build_review_queue
from inbox_guard.domain.review import SenderGroup, SenderKey
from inbox_guard.domain.unsubscribe import (
    UnsubscribeMethod,
    plan_unsubscribe,
)
from inbox_guard.storage.decision_store import DecisionStore, ReviewDecision

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}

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
    "unsubscribe_domain_mismatch": "Domínio de descadastro diferente",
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
    Nesta etapa, os botões apenas registram sua decisão localmente;
    nenhum descadastro ou bloqueio é executado ainda.
  </p>

  <section class="card">
  <h2>Resumo dos métodos de descadastro</h2>
  <ul>
    {% for label, count in method_summary %}
      <li>{{ label }}: {{ count }}</li>
    {% endfor %}
  </ul>
</section>

  {% if not items %}
    <p>Nenhum remetente para revisar.</p>
  {% endif %}

  {% for item in items %}
    <section class="card">
      <h2>{{ item.sender_name or item.sender_email }}</h2>
      <p class="meta">
        {{ item.sender_email }}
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
    csrf_token: str | None = None,
) -> FastAPI:
    """Cria o aplicativo web local do Inbox Guard."""
    app = FastAPI(
        title="Inbox Guard",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    expected_csrf_token = csrf_token or secrets.token_urlsafe(32)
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
        html = template.render(
            items=[_item_view(item) for item in queue],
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

    return app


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


def _item_view(item: ReviewItem) -> dict[str, object]:
    """Prepara os dados de um item para o template."""
    group = item.group
    representative = group.representative_summary
    unsubscribe_plan = plan_unsubscribe(group)

    return {
        "account_id": group.key.account_id,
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
        "warnings": [
            WARNING_LABELS.get(warning, warning)
            for warning in representative.warnings
        ],
    }