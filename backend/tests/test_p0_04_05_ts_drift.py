import os
import subprocess
import pytest
import tempfile
import shutil

@pytest.mark.phase0
def test_p0_04_drift(tmp_path):
    # Get project root
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    project_root = os.path.dirname(backend_dir)
    frontend_dir = os.path.join(project_root, 'frontend')

    # Run export_schemas.py
    # using current venv's python
    import sys
    python_exe = sys.executable
    subprocess.run([python_exe, "scripts/export_schemas.py"], cwd=backend_dir, check=True)

    # Run pnpm gen:types
    # First ensure we have a pnpm command available
    # For CI/Local compatibility we just use a subprocess shell call
    subprocess.run(["pnpm", "gen:types"], cwd=frontend_dir, check=True, shell=False)

    # Check git diff --exit-code
    # The evals spec says "git diff --exit-code clean"
    result = subprocess.run(["git", "diff", "--exit-code", "shared/", "frontend/lib/types/"], cwd=project_root)
    assert result.returncode == 0, "Drift detected: Schemas or types do not match committed code."

    # Negative test: corrupt one generated file -> job fails
    plan_ts_path = os.path.join(frontend_dir, 'lib', 'types', 'plan.ts')
    with open(plan_ts_path, 'r', encoding='utf-8') as f:
        original_content = f.read()

    try:
        with open(plan_ts_path, 'a', encoding='utf-8') as f:
            f.write("\n// CORRUPTION\n")
        
        result_corrupted = subprocess.run(["git", "diff", "--exit-code", "frontend/lib/types/plan.ts"], cwd=project_root)
        assert result_corrupted.returncode != 0, "Diff exit code should be non-zero after corruption."
    finally:
        # Restore
        with open(plan_ts_path, 'w', encoding='utf-8') as f:
            f.write(original_content)

@pytest.mark.phase0
def test_p0_05_ts_contract():
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    project_root = os.path.dirname(backend_dir)
    frontend_dir = os.path.join(project_root, 'frontend')

    # create test_literal.ts
    test_file_path = os.path.join(frontend_dir, "lib", "types", "test_literal.ts")
    ts_content = """
import { PlanDocument } from "./plan";

const testPlan: PlanDocument = {
    plan_version: 1,
    at_a_glance: {
        links: [],
        kb_ids: [],
        city_sequence: [],
        nights_per_city: []
    },
    reasoning: {
        links: [],
        kb_ids: [],
        rejected_options: []
    },
    days: [],
    stays: [],
    logistics: {
        links: [],
        kb_ids: [],
        legs: [],
        booking_checklist: []
    },
    ledger: {
        links: [],
        kb_ids: [],
        categories: [],
        total_estimated: 0,
        levers_to_cut_or_upgrade: []
    },
    practical: {
        links: [],
        kb_ids: [],
        packing_list: [],
        scam_warnings: [],
        emergency_contacts: [],
        key_phrases: []
    },
    contingencies: {
        rain_day_alternates: [],
        delay_fallbacks: []
    }
};
console.log(testPlan);
"""
    try:
        with open(test_file_path, 'w', encoding='utf-8') as f:
            f.write(ts_content)

        # Run tsc --noEmit
        result = subprocess.run(["pnpm", "exec", "tsc", "--noEmit"], cwd=frontend_dir)
        assert result.returncode == 0, "TypeScript compilation failed."
    finally:
        if os.path.exists(test_file_path):
            os.remove(test_file_path)
