"""Phase 8 §4.1/EC-I-04: PDF export.

Renders the *same* `PlanDocument` tree the web app renders (no separate
content path) through a print-designed Jinja2 template, then WeasyPrint.
Jinja2 autoescaping is on for this template specifically (unlike
`app/llm/prompts.py`'s prompt-template environment, which is a different
purpose) -- an entity name containing `<script>...</script>` (EC-H-06's
planted adversarial row) lands in the PDF as inert, escaped text, never as
markup WeasyPrint would try to execute.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path

import qrcode
from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

from app.orchestrator.blackboard import Blackboard

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)

# EC-I-04: a 200-activity adversarial plan must still render <10s and stay
# memory-bounded. WeasyPrint has no streaming render mode, so instead of
# fighting that, we cap full day-by-day rendering at a generous bound and
# note that the (already-unbounded-safe) web view has the rest -- a normal
# trip (rarely more than ~20-30 days) never hits this.
MAX_DAYS_FULL_RENDER = 30


def _qr_data_uri(url: str) -> str:
    img = qrcode.make(url, box_size=4, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def render_plan_html(bb: Blackboard, share_url: str) -> str:
    plan = bb.draft_plan
    if plan is None:
        raise ValueError("no plan to export")

    days = plan.days
    truncated_days_count = max(0, len(days) - MAX_DAYS_FULL_RENDER)
    rendered_days = days[:MAX_DAYS_FULL_RENDER]

    template = _env.get_template("plan.html")
    return template.render(
        plan=plan,
        days=rendered_days,
        truncated_days_count=truncated_days_count,
        qr_data_uri=_qr_data_uri(share_url),
        share_url=share_url,
    )


def render_plan_pdf(bb: Blackboard, share_url: str) -> bytes:
    html = render_plan_html(bb, share_url)
    return HTML(string=html, base_url=str(TEMPLATES_DIR)).write_pdf()
