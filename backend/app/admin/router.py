"""Phase 8 §4.4: `/admin` -- HTTP-basic-gated, server-rendered, internal-
quality observability page. Deliberately no design budget spent here (the
phase's own guardrail): plain tables, no charting library, no auth beyond
basic auth via env.
"""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.admin import queries
from app.settings import settings

router = APIRouter()
security = HTTPBasic()

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


def require_admin(credentials: Annotated[HTTPBasicCredentials, Depends(security)]) -> str:
    if not settings.ADMIN_BASIC_PASSWORD:
        raise HTTPException(status_code=503, detail="admin is not configured on this deployment")
    user_ok = secrets.compare_digest(credentials.username, settings.ADMIN_BASIC_USER)
    pass_ok = secrets.compare_digest(credentials.password, settings.ADMIN_BASIC_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(status_code=401, detail="invalid admin credentials", headers={"WWW-Authenticate": "Basic"})
    return credentials.username


@router.get("/admin", response_class=HTMLResponse)
async def admin_page(_user: Annotated[str, Depends(require_admin)]) -> HTMLResponse:
    session_factory = _session_factory()

    context = {
        "cost_by_agent": await queries.cost_and_tokens_by_agent(session_factory),
        "latency": await queries.agent_latency_percentiles(session_factory),
        "plans_per_day": await queries.plans_per_day(session_factory),
        "verification": await queries.verification_failure_rate_by_domain(session_factory),
        "kb_freshness": await queries.kb_freshness(session_factory),
        "budget": await queries.budget_consumption(session_factory),
        "feedback": await queries.feedback_by_section(session_factory),
        "product_metrics": await queries.product_metrics_summary(session_factory),
    }
    html = _env.get_template("admin.html").render(**context)
    return HTMLResponse(content=html)
