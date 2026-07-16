import os
import subprocess
import time
import urllib.request

import pytest

# Isolated compose project name: this test's `down -v` must never be able to
# touch a developer's persistent `backend_postgres_data` volume (the default
# project name derived from the directory). Using a dedicated project name
# gives this test its own network/volume/container namespace entirely.
COMPOSE_PROJECT = "travel-planner-infra-test"
COMPOSE_ARGS = ["docker", "compose", "-p", COMPOSE_PROJECT]
API_PORT = 8100
POSTGRES_PORT = 5433
HEALTHZ_URL = f"http://localhost:{API_PORT}/healthz"
# Cold boot installs ~80 packages (torch, transformers, sentence-transformers)
# via `uv pip install -e .` with no image layer cache - budget for that, not
# just container start time.
BOOT_TIMEOUT_SECONDS = 240

def is_docker_running():
    try:
        result = subprocess.run(["docker", "info"], capture_output=True, text=True)
        return result.returncode == 0
    except FileNotFoundError:
        return False

@pytest.mark.phase0
def test_p0_08_infra():
    if not is_docker_running():
        pytest.skip("Docker is not available or not running. Skipping infra test.")

    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = {**os.environ, "API_PORT": str(API_PORT), "POSTGRES_PORT": str(POSTGRES_PORT)}

    # Ensure clean state (scoped to this test's own isolated project - never
    # the developer's default-named stack)
    subprocess.run([*COMPOSE_ARGS, "down", "-v"], cwd=backend_dir, env=env, check=False, capture_output=True)

    def boot_and_check():
        subprocess.run([*COMPOSE_ARGS, "up", "-d"], cwd=backend_dir, env=env, check=True)

        start_time = time.time()
        postgres_healthy = False
        api_healthy = False
        postgres_container = f"{COMPOSE_PROJECT}-postgres-1"

        while time.time() - start_time < BOOT_TIMEOUT_SECONDS:
            # Check postgres health
            if not postgres_healthy:
                result = subprocess.run(
                    ["docker", "inspect", "--format", "{{json .State.Health.Status}}", postgres_container],
                    capture_output=True, text=True
                )
                if result.returncode == 0 and "healthy" in result.stdout:
                    postgres_healthy = True

            # Check api /healthz
            if not api_healthy:
                try:
                    response = urllib.request.urlopen(HEALTHZ_URL, timeout=1)
                    if response.getcode() == 200:
                        api_healthy = True
                except Exception:
                    pass

            if postgres_healthy and api_healthy:
                break

            time.sleep(2)

        # Cleanup for the next run or end of test (still scoped to the
        # isolated project - safe to tear down including volumes)
        subprocess.run([*COMPOSE_ARGS, "down", "-v"], cwd=backend_dir, env=env, check=False, capture_output=True)

        assert postgres_healthy, f"Postgres did not become healthy within {BOOT_TIMEOUT_SECONDS} seconds."
        assert api_healthy, f"API /healthz did not return 200 within {BOOT_TIMEOUT_SECONDS} seconds."

    try:
        # First boot
        boot_and_check()

        # Second boot (idempotent boot)
        boot_and_check()
    finally:
        subprocess.run([*COMPOSE_ARGS, "down", "-v"], cwd=backend_dir, env=env, check=False, capture_output=True)
