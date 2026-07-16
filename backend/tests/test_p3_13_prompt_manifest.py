"""EV-P3-12 / EC-F-13: a prompt file edited without a version bump must fail
CI. `scripts/check_prompt_manifest.py` computes a sha256 of each prompt's
body (post-frontmatter) and compares it against the committed
`app/prompts/manifest.json`; a bumped version (new `.vN.md` file) with
`--write` re-run stays green.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _run_check(cwd: Path, extra_args: list[str] | None = None) -> subprocess.CompletedProcess:
    script = cwd / "scripts" / "check_prompt_manifest.py"
    return subprocess.run(
        [sys.executable, str(script), *(extra_args or [])],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


@pytest.mark.phase3
@pytest.mark.ec("EC-F-13")
def test_p3_13_committed_manifest_matches_repo_prompts():
    result = _run_check(BACKEND_DIR)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK:" in result.stdout


@pytest.mark.phase3
@pytest.mark.ec("EC-F-13")
def test_p3_13_body_edit_without_version_bump_fails_the_guard(tmp_path):
    # Work on a throwaway copy of the backend tree's prompts/scripts so we
    # never touch the real committed manifest.
    sandbox = tmp_path / "backend"
    shutil.copytree(BACKEND_DIR / "app" / "prompts", sandbox / "app" / "prompts")
    shutil.copytree(BACKEND_DIR / "scripts", sandbox / "scripts")

    ok = _run_check(sandbox)
    assert ok.returncode == 0, ok.stdout + ok.stderr

    # Edit a prompt's body content without renaming the file / bumping its version.
    stub_path = sandbox / "app" / "prompts" / "intake" / "stub.v1.md"
    original = stub_path.read_text()
    stub_path.write_text(original + "\nThis instruction was added silently.\n")

    tampered = _run_check(sandbox)
    assert tampered.returncode == 1
    assert "CHANGED without a version bump" in tampered.stdout
    assert "intake/stub.v1.md" in tampered.stdout


@pytest.mark.phase3
@pytest.mark.ec("EC-F-13")
def test_p3_13_version_bump_plus_rewrite_manifest_passes(tmp_path):
    sandbox = tmp_path / "backend"
    shutil.copytree(BACKEND_DIR / "app" / "prompts", sandbox / "app" / "prompts")
    shutil.copytree(BACKEND_DIR / "scripts", sandbox / "scripts")

    stub_v1 = sandbox / "app" / "prompts" / "intake" / "stub.v1.md"
    stub_v2 = sandbox / "app" / "prompts" / "intake" / "stub.v2.md"
    stub_v2.write_text(stub_v1.read_text() + "\nA deliberate, version-bumped change.\n")
    stub_v1.unlink()

    # Before re-writing the manifest, the new file is unrecognized.
    before = _run_check(sandbox)
    assert before.returncode == 1
    assert "NEW (not in manifest)" in before.stdout

    write_result = _run_check(sandbox, ["--write"])
    assert write_result.returncode == 0

    manifest = json.loads((sandbox / "app" / "prompts" / "manifest.json").read_text())
    assert "intake/stub.v2.md" in manifest
    assert "intake/stub.v1.md" not in manifest

    after = _run_check(sandbox)
    assert after.returncode == 0, after.stdout + after.stderr
