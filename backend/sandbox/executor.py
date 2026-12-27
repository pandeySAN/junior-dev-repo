"""Command execution.

Two very different things run here and they are kept separate on purpose:

* ``SandboxExecutor``  - runs commands from the *untrusted repository* (tests,
  installs). In the default ``docker`` mode these run in a locked-down container.
* ``Git``              - runs a fixed set of git commands on the host, always via
  argv (never a shell), with a scrubbed environment and the token passed as an
  HTTP header so it is never written to ``.git/config``.
"""
import asyncio
import base64
import os
import shlex
import shutil
import uuid
from typing import List, Optional, Sequence, Tuple

from config import settings

SAFE_ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")


class SandboxUnavailable(RuntimeError):
    pass


def scrubbed_env(extra: Optional[dict] = None) -> dict:
    """A minimal environment: no API keys or tokens inherited from the server."""
    env = {k: os.environ[k] for k in SAFE_ENV_KEYS if k in os.environ}
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env["GIT_TERMINAL_PROMPT"] = "0"
    if extra:
        env.update(extra)
    return env


def build_docker_cmd(cwd: str, cmd: str, network: bool = False, env: Optional[dict] = None) -> List[str]:
    args = [
        "docker", "run", "--rm",
        "--network", "bridge" if network else "none",
        "--cpus", str(settings.sandbox_cpus),
        "--memory", settings.sandbox_memory,
        "--pids-limit", str(settings.sandbox_pids_limit),
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--read-only",
        "--tmpfs", "/tmp:rw,size=256m",
        "-v", f"{os.path.realpath(cwd)}:/workspace:rw",
        "-w", "/workspace",
        "-e", "HOME=/tmp",
    ]
    if hasattr(os, "getuid"):
        args += ["--user", f"{os.getuid()}:{os.getgid()}"]
    for k, v in (env or {}).items():
        args += ["-e", f"{k}={v}"]
    args += [settings.sandbox_image, "sh", "-c", cmd]
    return args


async def _exec(argv: Sequence[str], cwd: Optional[str], env: dict, timeout: int) -> Tuple[int, str, str]:
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=cwd, env=env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode, out.decode(errors="replace"), err.decode(errors="replace")
    except asyncio.TimeoutError:
        if proc is not None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        return -1, "", f"Timeout after {timeout}s"
    except FileNotFoundError as exc:
        return 127, "", f"command not found: {exc.filename}"


class SandboxExecutor:
    def __init__(self, cwd: str):
        self.cwd = cwd

    @staticmethod
    def check_available() -> None:
        mode = settings.sandbox_mode
        if mode == "docker":
            if not shutil.which("docker"):
                raise SandboxUnavailable(
                    "Docker is not installed or not on PATH. Install Docker and run "
                    "scripts/build_sandbox.sh, or set SANDBOX_MODE=local and "
                    "ALLOW_LOCAL_SANDBOX=true on a disposable machine."
                )
        elif mode == "local":
            if not settings.allow_local_sandbox:
                raise SandboxUnavailable(
                    "SANDBOX_MODE=local runs untrusted repository code on this machine. "
                    "Set ALLOW_LOCAL_SANDBOX=true to confirm you accept that risk."
                )
        else:
            raise SandboxUnavailable(f"Unknown SANDBOX_MODE: {mode}")

    async def run(self, cmd: str, timeout: Optional[int] = None, network: bool = False,
                  env: Optional[dict] = None) -> Tuple[int, str, str]:
        """Run a shell command from the repo under test, isolated."""
        timeout = timeout or settings.sandbox_timeout
        self.check_available()
        if settings.sandbox_mode == "docker":
            argv = build_docker_cmd(self.cwd, cmd, network, env)
            name = f"jda-{uuid.uuid4().hex[:12]}"
            argv[2:2] = ["--name", name]
            result = await _exec(argv, None, scrubbed_env(), timeout + 15)
            if result[0] == -1:  # killing the docker CLI does not stop the container
                await _exec(["docker", "rm", "-f", name], None, scrubbed_env(), 30)
            return result
        # The commands are written for the container's /workspace mount.
        cmd = cmd.replace("/workspace", shlex.quote(os.path.realpath(self.cwd)))
        return await _exec(["sh", "-c", cmd], self.cwd, scrubbed_env(env), timeout)

    async def run_lines(self, cmd: str, timeout: Optional[int] = None, network: bool = False,
                        env: Optional[dict] = None) -> Tuple[int, list]:
        code, stdout, stderr = await self.run(cmd, timeout, network, env)
        lines = [["", l] for l in stdout.splitlines()]
        lines += [["r", l] for l in stderr.splitlines() if stderr.strip()]
        return code, lines


class Git:
    """Host-side git via argv. Never builds a shell string."""

    def __init__(self, cwd: str, token: str = ""):
        self.cwd = cwd
        self.token = token

    def _prefix(self, auth: bool) -> List[str]:
        p = ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.ext.allow=never",
             "-c", "protocol.file.allow=never", "-c", "user.name=Junior Dev Agent",
             "-c", "user.email=agent@users.noreply.github.com"]
        if auth and self.token:
            basic = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
            p += ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]
        return p

    async def run(self, *args: str, auth: bool = False, timeout: int = 120) -> Tuple[int, str, str]:
        return await _exec(self._prefix(auth) + list(args), self.cwd, scrubbed_env(), timeout)

    async def ok(self, *args: str, auth: bool = False, timeout: int = 120) -> bool:
        code, _, _ = await self.run(*args, auth=auth, timeout=timeout)
        return code == 0
