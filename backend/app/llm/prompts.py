import importlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel

from app.llm.types import ModelTier

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?\n)---\s*\n(.*)$", re.DOTALL)
_FILENAME_RE = re.compile(r"^(?P<prompt_id>.+)\.v(?P<version>\d+)\.md$")

_jinja_env = Environment(undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)


class PromptNotFound(Exception):
    pass


class PromptFrontmatterError(Exception):
    pass


def _resolve_dotted(dotted: str) -> type[BaseModel]:
    module_path, _, attr = dotted.rpartition(".")
    if not module_path:
        raise PromptFrontmatterError(f"output_schema must be a dotted path, got {dotted!r}")
    module = importlib.import_module(module_path)
    obj = getattr(module, attr)
    if not (isinstance(obj, type) and issubclass(obj, BaseModel)):
        raise PromptFrontmatterError(f"{dotted} is not a Pydantic BaseModel subclass")
    return obj


@dataclass(frozen=True)
class PromptTemplate:
    agent: str
    prompt_id: str
    version: int
    tier: ModelTier
    max_output_tokens: int
    output_schema: type[BaseModel]
    description: str
    body: str

    def render(self, payload: dict[str, Any]) -> str:
        template = _jinja_env.from_string(self.body)
        return template.render(payload=payload, payload_json=_dumps(payload), **payload)


def _dumps(payload: dict[str, Any]) -> str:
    import json

    return json.dumps(payload, indent=2, sort_keys=True, default=str)


def _parse_file(agent: str, path: Path) -> PromptTemplate:
    m = _FILENAME_RE.match(path.name)
    if not m:
        raise PromptFrontmatterError(f"prompt filename must be {{prompt_id}}.v{{N}}.md, got {path.name}")
    prompt_id = m.group("prompt_id")
    version = int(m.group("version"))

    raw = path.read_text()
    fm_match = _FRONTMATTER_RE.match(raw)
    if not fm_match:
        raise PromptFrontmatterError(f"{path} is missing YAML frontmatter")
    frontmatter = yaml.safe_load(fm_match.group(1)) or {}
    body = fm_match.group(2)

    required = {"tier", "max_output_tokens", "output_schema", "description"}
    missing = required - frontmatter.keys()
    if missing:
        raise PromptFrontmatterError(f"{path} frontmatter missing keys: {sorted(missing)}")

    return PromptTemplate(
        agent=agent,
        prompt_id=prompt_id,
        version=version,
        tier=ModelTier(frontmatter["tier"]),
        max_output_tokens=int(frontmatter["max_output_tokens"]),
        output_schema=_resolve_dotted(frontmatter["output_schema"]),
        description=str(frontmatter["description"]),
        body=body,
    )


@lru_cache(maxsize=None)
def _load_versions(agent: str, prompt_id: str) -> tuple[PromptTemplate, ...]:
    agent_dir = PROMPTS_DIR / agent
    if not agent_dir.is_dir():
        raise PromptNotFound(f"no prompt directory for agent {agent!r}")
    matches = [
        _parse_file(agent, p)
        for p in agent_dir.glob(f"{prompt_id}.v*.md")
        if _FILENAME_RE.match(p.name) and _FILENAME_RE.match(p.name).group("prompt_id") == prompt_id  # type: ignore[union-attr]
    ]
    if not matches:
        raise PromptNotFound(f"no prompt files for {agent}/{prompt_id}")
    return tuple(sorted(matches, key=lambda t: t.version))


def load(agent: str, prompt_id: str, version: int | None = None) -> PromptTemplate:
    versions = _load_versions(agent, prompt_id)
    if version is None:
        return versions[-1]
    for t in versions:
        if t.version == version:
            return t
    raise PromptNotFound(f"{agent}/{prompt_id} has no version {version}")
