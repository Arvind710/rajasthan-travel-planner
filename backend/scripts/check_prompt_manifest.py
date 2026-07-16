"""EC-F-13 CI guard: every prompt file's body must be hashed in
`app/prompts/manifest.json`, keyed by its `{agent}/{filename}`. If someone
edits a prompt's body without bumping its `.vN.md` version, the file's hash no
longer matches its old manifest entry -- the whole point, since fixtures are
keyed by (prompt_id, version, ...) and a silent body edit under an unchanged
version would make replay honor a fixture recorded against different wording.

Usage:
    python scripts/check_prompt_manifest.py           # verify (CI mode)
    python scripts/check_prompt_manifest.py --write    # regenerate the manifest
"""

import hashlib
import json
import sys
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "app" / "prompts"
MANIFEST_PATH = PROMPTS_DIR / "manifest.json"

_FRONTMATTER_RE = None  # set below, avoids importing app.llm.prompts (heavier deps)


def _split_frontmatter(raw: str) -> str:
    """Returns just the body (post frontmatter) so a frontmatter-only edit
    (e.g. fixing a typo in `description`) doesn't require a version bump --
    only the instructions the model actually sees matter here."""
    import re

    global _FRONTMATTER_RE
    if _FRONTMATTER_RE is None:
        _FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n(.*)$", re.DOTALL)
    m = _FRONTMATTER_RE.match(raw)
    return m.group(1) if m else raw


def compute_manifest() -> dict[str, str]:
    manifest: dict[str, str] = {}
    for agent_dir in sorted(p for p in PROMPTS_DIR.iterdir() if p.is_dir()):
        for prompt_file in sorted(agent_dir.glob("*.v*.md")):
            key = f"{agent_dir.name}/{prompt_file.name}"
            body = _split_frontmatter(prompt_file.read_text())
            manifest[key] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return manifest


def main() -> int:
    write = "--write" in sys.argv
    computed = compute_manifest()

    if write:
        MANIFEST_PATH.write_text(json.dumps(computed, indent=2, sort_keys=True) + "\n")
        print(f"wrote {len(computed)} entries to {MANIFEST_PATH}")
        return 0

    if not MANIFEST_PATH.exists():
        print(f"FAIL: {MANIFEST_PATH} does not exist. Run with --write to generate it.")
        return 1

    recorded = json.loads(MANIFEST_PATH.read_text())

    mismatches = []
    for key, hash_ in sorted(computed.items()):
        if key not in recorded:
            mismatches.append(f"  NEW (not in manifest): {key}")
        elif recorded[key] != hash_:
            mismatches.append(f"  CHANGED without a version bump: {key}")
    for key in sorted(set(recorded) - set(computed)):
        mismatches.append(f"  REMOVED (still in manifest): {key}")

    if mismatches:
        print("FAIL: prompt content hash <-> version manifest mismatch:")
        print("\n".join(mismatches))
        print("\nIf this is a deliberate content change, bump the prompt file's version "
              "(rename to the next .vN.md) and re-run with --write.")
        return 1

    print(f"OK: {len(computed)} prompt files match {MANIFEST_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
