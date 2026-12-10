import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def run_create(tmp_path, env_file: str):
    """Run create-container-whisper.sh in a scratch copy with fake docker and git."""
    shutil.copy(ROOT / "create-container-whisper.sh", tmp_path)
    (tmp_path / ".env").write_text(env_file)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "docker.log"
    (bin_dir / "docker").write_text(f'#!/bin/sh\necho "$@" >> "{log}"\necho sha256:x\n')
    (bin_dir / "git").write_text("#!/bin/sh\necho abc1234\n")
    for tool in ("docker", "git"):
        (bin_dir / tool).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    env.pop("WHISPER_BIND", None)
    env.pop("WHISPER_ALLOWED_HOSTS", None)
    result = subprocess.run(["bash", str(tmp_path / "create-container-whisper.sh")],
                            env=env, capture_output=True, text=True)
    calls = log.read_text().splitlines() if log.exists() else []
    return result, calls


@pytest.mark.parametrize("bind", ["0.0.0.0", "0", "::", "[::]", "*"])
def test_a_wildcard_bind_is_refused_before_docker(tmp_path, bind):
    result, calls = run_create(tmp_path, f'WHISPER_BIND="{bind}"\n')
    assert result.returncode == 1
    assert "LAN address" in result.stderr
    assert calls == []


def test_a_lan_bind_builds_before_replacing_and_passes_the_hosts(tmp_path):
    result, calls = run_create(tmp_path, "WHISPER_BIND=10.0.0.5\nWHISPER_ALLOWED_HOSTS=whisper.lan\n")
    assert result.returncode == 0, result.stderr
    verbs = [call.split()[0] + " " + call.split()[1] for call in calls]
    assert verbs.index("build --build-arg") < verbs.index("rm -f")
    run = next(call for call in calls if call.startswith("run "))
    assert "-p 10.0.0.5:8007:8000" in run
    assert "WHISPER_ALLOWED_HOSTS=10.0.0.5,whisper.lan" in run
