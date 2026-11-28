import os

import pytest

from config import settings
from sandbox.executor import Git, SandboxExecutor, SandboxUnavailable, build_docker_cmd, scrubbed_env


def test_docker_command_is_locked_down(tmp_path):
    cmd = build_docker_cmd(str(tmp_path), "pytest", network=False)
    joined = " ".join(cmd)
    for flag in ["--network none", "--cap-drop ALL", "no-new-privileges", "--read-only", "--pids-limit", "--memory", "--cpus"]:
        assert flag in joined
    assert "docker.sock" not in joined
    assert cmd[-3:] == [settings.sandbox_image, "sh", "-c"] or cmd[-1] == "pytest"
    assert "--network bridge" in " ".join(build_docker_cmd(str(tmp_path), "pip install", network=True))


def test_scrubbed_env_drops_secrets(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    env = scrubbed_env()
    assert "OPENAI_API_KEY" not in env and "GITHUB_TOKEN" not in env


async def test_local_mode_refused_without_opt_in(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "sandbox_mode", "local")
    monkeypatch.setattr(settings, "allow_local_sandbox", False)
    with pytest.raises(SandboxUnavailable):
        await SandboxExecutor(str(tmp_path)).run("echo hi")


async def test_local_mode_runs_without_secrets_and_times_out(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "sandbox_mode", "local")
    monkeypatch.setattr(settings, "allow_local_sandbox", True)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    ex = SandboxExecutor(str(tmp_path))
    code, out, _ = await ex.run("echo [$OPENAI_API_KEY]")
    assert code == 0 and out.strip() == "[]"
    code, _, err = await ex.run("sleep 5", timeout=1)
    assert code == -1 and "Timeout" in err


async def test_docker_mode_without_docker_fails_clearly(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "sandbox_mode", "docker")
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(SandboxUnavailable, match="Docker"):
        await SandboxExecutor(str(tmp_path)).run("echo hi")


async def test_git_never_uses_shell_and_hides_token(tmp_path):
    g = Git(str(tmp_path), token="ghp_supersecret")
    code, out, _ = await g.run("init", "-q")
    assert code == 0
    # a hostile commit message is just an argument
    (tmp_path / "f.txt").write_text("x")
    await g.run("add", "-A")
    marker = tmp_path / "pwned"
    code, _, _ = await g.run("commit", "-m", f'x"; touch {marker}; "')
    assert code == 0 and not marker.exists()
    cfg = (tmp_path / ".git" / "config").read_text()
    assert "ghp_supersecret" not in cfg
    assert any("extraheader" in a for a in g._prefix(True))
    assert not any("extraheader" in a for a in g._prefix(False))
