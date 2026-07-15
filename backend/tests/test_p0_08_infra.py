import os
import subprocess
import time
import urllib.request
import pytest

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
    
    # Ensure clean state
    subprocess.run(["docker", "compose", "down", "-v"], cwd=backend_dir, check=False, capture_output=True)

    def boot_and_check():
        subprocess.run(["docker", "compose", "up", "-d"], cwd=backend_dir, check=True)
        
        start_time = time.time()
        postgres_healthy = False
        api_healthy = False

        while time.time() - start_time < 60:
            # Check postgres health
            if not postgres_healthy:
                result = subprocess.run(
                    ["docker", "inspect", "--format", "{{json .State.Health.Status}}", "backend-postgres-1"], 
                    capture_output=True, text=True
                )
                if result.returncode == 0 and "healthy" in result.stdout:
                    postgres_healthy = True

            # Check api /healthz
            if not api_healthy:
                try:
                    response = urllib.request.urlopen("http://localhost:8000/healthz", timeout=1)
                    if response.getcode() == 200:
                        api_healthy = True
                except Exception:
                    pass

            if postgres_healthy and api_healthy:
                break
            
            time.sleep(2)

        # Cleanup for the next run or end of test
        subprocess.run(["docker", "compose", "down"], cwd=backend_dir, check=False, capture_output=True)

        assert postgres_healthy, "Postgres did not become healthy within 60 seconds."
        assert api_healthy, "API /healthz did not return 200 within 60 seconds."

    # First boot
    boot_and_check()
    
    # Second boot (idempotent boot)
    boot_and_check()
