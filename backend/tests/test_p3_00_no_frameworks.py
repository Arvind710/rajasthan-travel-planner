import os
import subprocess

import pytest


@pytest.mark.phase3
def test_p3_00_no_langchain_class_frameworks():
    """architecture.md: hand-rolled orchestrator only. No LangChain/LlamaIndex/
    CrewAI/AutoGen imports anywhere in the backend."""
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    project_root = os.path.dirname(backend_dir)

    forbidden = r"^\s*(import|from)\s+(langchain|llama_index|crewai|autogen)(\.|$| )"
    cmd = [
        "git",
        "grep",
        "--untracked",
        "-nE",
        forbidden,
        "--",
        "backend",
        ":!backend/tests/test_p3_00_no_frameworks.py",
        ":!backend/.venv",
    ]
    result = subprocess.run(cmd, cwd=project_root, capture_output=True, text=True)

    # git grep exits 1 when nothing matches -- that's the success case here.
    assert result.returncode == 1, f"Found forbidden framework imports:\n{result.stdout}"
    assert not result.stdout.strip()
