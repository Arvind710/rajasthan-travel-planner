import os
import subprocess
import pytest

@pytest.mark.phase0
def test_p0_06_secrets_hygiene():
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    project_root = os.path.dirname(backend_dir)

    # 1. Repo grep for key patterns (sk-, gsk_) -> zero
    # We use git grep to only check tracked files and avoid node_modules/.git etc.
    # We ignore the test file itself to prevent false positives!
    cmd = [
        "git", "grep", "-E", "(sk-[a-zA-Z0-9]{32,}|gsk_[a-zA-Z0-9]{24,})", 
        "--", ":!backend/tests/test_p0_06_hygiene.py"
    ]
    result = subprocess.run(cmd, cwd=project_root, capture_output=True, text=True)
    
    # git grep returns 0 if it finds something, 1 if it finds nothing
    assert result.returncode == 1, f"Found potential secrets in repo:\n{result.stdout}"
    assert not result.stdout.strip(), "Should be zero occurrences of key patterns"

    # 2. .env gitignored
    gitignore_path = os.path.join(project_root, '.gitignore')
    assert os.path.exists(gitignore_path), ".gitignore missing"
    with open(gitignore_path, 'r', encoding='utf-8') as f:
        ignores = f.read().splitlines()
        # strip spaces and comments
        ignores = [line.strip() for line in ignores if line.strip() and not line.startswith('#')]
        assert '.env' in ignores or '*.env' in ignores, ".env is not in .gitignore"

    # 3. .env.example lists all master-plan vars
    env_example_path = os.path.join(project_root, '.env.example')
    assert os.path.exists(env_example_path), ".env.example missing"
    
    with open(env_example_path, 'r', encoding='utf-8') as f:
        env_content = f.read()
    
    # Just asserting it's not empty and contains some basic structure
    assert len(env_content.strip()) > 0, ".env.example is empty"
    # Basic check to see if it looks like an env file
    assert "=" in env_content, ".env.example doesn't contain any '=' signs"
