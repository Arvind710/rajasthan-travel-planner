import hashlib
import json
from pathlib import Path
from typing import Any


def canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def fixture_key(prompt_id: str, prompt_version: int, payload: dict[str, Any], tier: str) -> str:
    raw = f"{prompt_id}|v{prompt_version}|{tier}|{canonical_json(payload)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class FixtureStore:
    """Records/replays LLM responses to disk so tests never hit the network.

    Layout: {base_dir}/{agent}/{key}.json
    """

    def __init__(self, base_dir: Path | str) -> None:
        self.base_dir = Path(base_dir)

    def _path(self, agent: str, key: str) -> Path:
        return self.base_dir / agent / f"{key}.json"

    def load(self, agent: str, key: str) -> dict[str, Any] | None:
        path = self._path(agent, key)
        if not path.exists():
            return None
        return json.loads(path.read_text())

    def save(self, agent: str, key: str, record: dict[str, Any]) -> None:
        path = self._path(agent, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, sort_keys=True, default=str))
