"""Traceability gate described in evals.md §0.1.

Parses `Docs/edgecase.md` (severity per EC id) and `Docs/evals.md` (which EC/INV
ids each EV-P<phase>-<nn> row claims to cover), collects the `@pytest.mark.ec(...)`
/ `@pytest.mark.inv(...)` markers actually present in the test tree, runs those
tests, and fails if any S1 edge case owned by a phase already marked done in
PROGRESS.md lacks a *passing* marked eval. S2 ids are held to a >=90% pass bar;
the remainder must be listed in `evals/waivers.yaml`.

Usage: `python evals/coverage_check.py` (run from `backend/`).
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DOCS_DIR = REPO_ROOT / "Docs"
EDGECASE_MD = DOCS_DIR / "edgecase.md"
EVALS_MD = DOCS_DIR / "evals.md"
PROGRESS_MD = DOCS_DIR / "Implementation plan" / "PROGRESS.md"
TESTS_DIR = BACKEND_DIR / "tests"
WAIVERS_YAML = BACKEND_DIR / "evals" / "waivers.yaml"

EC_RE = re.compile(r"EC-[A-Z]+-\d+")
INV_RE = re.compile(r"INV-\d+")
# evals.md/edgecase.md shorthand for multiple ids sharing a category letter,
# e.g. "EC-E-09/10" or "EC-J-03/07/11/13" -> EC-E-09, EC-E-10 / EC-J-03, EC-J-07, ...
EC_SHORTHAND_RE = re.compile(r"EC-([A-Z]+)-(\d+(?:/\d+)+)")


def _expand_ec_ids(cell: str) -> set[str]:
    ids: set[str] = set(EC_RE.findall(cell))
    for category, digits in EC_SHORTHAND_RE.findall(cell):
        for n in digits.split("/"):
            ids.add(f"EC-{category}-{n}")
    return ids
EV_ROW_RE = re.compile(r"^\|\s*(EV-P(\d+)-\d+)\s*\|\s*(.*?)\s*\|")
# P4 onward switched from evals.md's P0-P3 table format to a narrative bullet
# list ("- EV-P4-A01 (EC-A-01): ..."), which EV_ROW_RE never matches -- this
# silently blinded the coverage gate for every phase after P3 (it reported
# green only because it found zero rows to check, not because it found zero
# gaps). Matches the parenthetical EC/INV citation right after the id.
EV_BULLET_RE = re.compile(r"^-\s+(EV-P(\d+)-\S+?)\s*\(([^)]+)\)")
PHASE_HEADER_RE = re.compile(r"^## P(\d+)\s*·")
EC_TABLE_ROW_RE = re.compile(r"^\|\s*(EC-[A-Z]+-\d+)\s*\|.*\|\s*([SU]\d)\s*\|\s*$")
PROGRESS_PHASE_RE = re.compile(r"^## \[[^\]]+\]\s+Phase\s+(\d+(?:/\d+)?)\b.*✅")


@dataclass
class EvRow:
    ev_id: str
    phase: int
    covers: set[str]


@dataclass
class CoverageReport:
    ev_rows: list[EvRow] = field(default_factory=list)
    ec_sev: dict[str, str] = field(default_factory=dict)
    completed_phases: set[int] = field(default_factory=set)
    marker_index: dict[str, set[str]] = field(default_factory=dict)  # ec/inv id -> nodeids
    passing_nodeids: set[str] = field(default_factory=set)
    all_marked_nodeids: set[str] = field(default_factory=set)
    waived_ec_ids: set[str] = field(default_factory=set)


def parse_evals_md() -> list[EvRow]:
    rows: list[EvRow] = []
    current_phase: int | None = None
    for line in EVALS_MD.read_text().splitlines():
        header_match = PHASE_HEADER_RE.match(line)
        if header_match:
            current_phase = int(header_match.group(1))
            continue
        row_match = EV_ROW_RE.match(line)
        if row_match and current_phase is not None:
            ev_id, _phase_str, covers_cell = row_match.groups()
            covers = _expand_ec_ids(covers_cell) | set(INV_RE.findall(covers_cell))
            rows.append(EvRow(ev_id=ev_id, phase=current_phase, covers=covers))
            continue
        bullet_match = EV_BULLET_RE.match(line.lstrip())
        if bullet_match and current_phase is not None:
            ev_id, _phase_str, covers_cell = bullet_match.groups()
            covers = _expand_ec_ids(covers_cell) | set(INV_RE.findall(covers_cell))
            if covers:
                rows.append(EvRow(ev_id=ev_id, phase=current_phase, covers=covers))
    return rows


def parse_edgecase_severities() -> dict[str, str]:
    sev: dict[str, str] = {}
    for line in EDGECASE_MD.read_text().splitlines():
        m = EC_TABLE_ROW_RE.match(line)
        if m:
            sev[m.group(1)] = m.group(2)
    return sev


def parse_completed_phases() -> set[int]:
    phases: set[int] = set()
    for line in PROGRESS_MD.read_text().splitlines():
        m = PROGRESS_PHASE_RE.match(line)
        if m:
            for part in m.group(1).split("/"):
                phases.add(int(part))
    return phases


def _marker_args(decorator: ast.expr) -> list[str]:
    if not isinstance(decorator, ast.Call):
        return []
    args: list[str] = []
    for a in decorator.args:
        if isinstance(a, ast.Constant) and isinstance(a.value, str):
            args.append(a.value)
    return args


def _marker_name(decorator: ast.expr) -> str | None:
    func = decorator.func if isinstance(decorator, ast.Call) else decorator
    # pytest.mark.ec(...) -> Attribute(value=Attribute(value=Name('pytest'), attr='mark'), attr='ec')
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def collect_markers() -> dict[str, set[str]]:
    """Returns {ec_or_inv_id: {nodeid, ...}} by statically parsing test files."""
    index: dict[str, set[str]] = {}
    for path in sorted(TESTS_DIR.rglob("test_*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        rel = path.relative_to(BACKEND_DIR)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not node.name.startswith("test_"):
                continue
            nodeid = f"{rel}::{node.name}"
            for dec in node.decorator_list:
                name = _marker_name(dec)
                if name not in ("ec", "inv"):
                    continue
                for arg in _marker_args(dec):
                    index.setdefault(arg, set()).add(nodeid)
    return index


def run_marked_tests() -> set[str]:
    """Runs every @ec/@inv-marked test, returns the set of nodeids that passed."""
    junit_path = BACKEND_DIR / ".coverage_check_junit.xml"
    cmd = [
        str(BACKEND_DIR / ".venv" / "bin" / "pytest"),
        "-m",
        "ec or inv",
        "-q",
        "--tb=short",
        f"--junitxml={junit_path}",
    ]
    subprocess.run(cmd, cwd=BACKEND_DIR, capture_output=True, text=True)

    if not junit_path.exists():
        return set()

    passing: set[str] = set()
    root = ET.parse(junit_path).getroot()
    for testcase in root.iter("testcase"):
        classname = testcase.get("classname", "")
        name = testcase.get("name", "")
        # classname looks like "tests.test_p3_02_budgeter" -> rebuild a tests/-relative path
        file_part = classname.replace(".", "/") + ".py"
        if file_part.startswith("tests/"):
            rel = file_part
        else:
            rel = "tests/" + file_part.split("tests/", 1)[-1] if "tests/" in file_part else file_part
        nodeid = f"{rel}::{name}"
        failed = testcase.find("failure") is not None or testcase.find("error") is not None
        skipped = testcase.find("skipped") is not None
        if not failed and not skipped:
            passing.add(nodeid)
    junit_path.unlink(missing_ok=True)
    return passing


def parse_waivers() -> set[str]:
    if not WAIVERS_YAML.exists():
        return set()
    import yaml

    data = yaml.safe_load(WAIVERS_YAML.read_text()) or []
    waived: set[str] = set()
    for entry in data:
        for ec_id in entry.get("ec_ids", []):
            waived.add(ec_id)
    return waived


def build_report() -> CoverageReport:
    report = CoverageReport()
    report.ev_rows = parse_evals_md()
    report.ec_sev = parse_edgecase_severities()
    report.completed_phases = parse_completed_phases()
    report.marker_index = collect_markers()
    report.passing_nodeids = run_marked_tests()
    report.waived_ec_ids = parse_waivers()
    return report


def check(report: CoverageReport) -> int:  # noqa: C901
    failures: list[str] = []
    s2_total = 0
    s2_covered = 0

    completed_ev_rows = [row for row in report.ev_rows if row.phase in report.completed_phases]

    seen_ec_ids: set[str] = set()
    for row in completed_ev_rows:
        for ec_id in row.covers:
            if not ec_id.startswith("EC-"):
                continue
            if ec_id in seen_ec_ids:
                continue
            seen_ec_ids.add(ec_id)

            sev = report.ec_sev.get(ec_id)
            nodeids = report.marker_index.get(ec_id, set())
            has_passing = any(n in report.passing_nodeids for n in nodeids)

            if sev == "S1":
                if not nodeids:
                    failures.append(
                        f"[S1] {ec_id} (phase {row.phase}, {row.ev_id}) has NO test carrying "
                        f"@pytest.mark.ec(\"{ec_id}\")"
                    )
                elif not has_passing:
                    failures.append(
                        f"[S1] {ec_id} (phase {row.phase}, {row.ev_id}) has marked test(s) "
                        f"{sorted(nodeids)} but none are passing"
                    )
            elif sev == "S2":
                s2_total += 1
                if has_passing or ec_id in report.waived_ec_ids:
                    s2_covered += 1
                elif not nodeids:
                    failures.append(
                        f"[S2, no waiver] {ec_id} (phase {row.phase}, {row.ev_id}) has no test "
                        f"and no entry in evals/waivers.yaml"
                    )

    print(f"Completed phases: {sorted(report.completed_phases)}")
    print(f"EC ids checked: {len(seen_ec_ids)}  |  S2 pass rate: "
          f"{s2_covered}/{s2_total} ({(100 * s2_covered / s2_total) if s2_total else 100:.0f}%)")

    if s2_total and (s2_covered / s2_total) < 0.90:
        failures.append(
            f"S2 pass rate {s2_covered}/{s2_total} is below the 90% gate (evals.md §0.5)"
        )

    if failures:
        print("\nCOVERAGE GATE FAILED:")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("\nCoverage gate green.")
    return 0


def main() -> int:
    report = build_report()
    return check(report)


if __name__ == "__main__":
    sys.exit(main())
