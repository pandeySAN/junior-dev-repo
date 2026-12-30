"""Detect how to install dependencies and run tests for a repository."""
import json
import os
from typing import Optional, Tuple

PY_DEPS_DIR = ".jda_deps"


def detect_runner(repo: str) -> Tuple[str, str]:
    """Return (runner, command). runner is one of pytest|npm|go|cargo|none."""
    def has(*names):
        return any(os.path.exists(os.path.join(repo, n)) for n in names)

    if has("pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml", "requirements.txt", "setup.py") or _has_py_tests(repo):
        return "pytest", f"PYTHONPATH=/workspace/{PY_DEPS_DIR}:/workspace pytest -v --tb=short -p no:cacheprovider 2>&1"
    if has("package.json"):
        try:
            scripts = json.load(open(os.path.join(repo, "package.json"))).get("scripts", {})
        except Exception:
            scripts = {}
        if "test" in scripts:
            return "npm", "npm test --silent 2>&1"
    if has("go.mod"):
        return "go", "go test ./... 2>&1"
    if has("Cargo.toml"):
        return "cargo", "cargo test 2>&1"
    return "none", ""


def _has_py_tests(repo: str) -> bool:
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in {".git", "node_modules", PY_DEPS_DIR, ".venv"}]
        if any(f.startswith("test_") and f.endswith(".py") for f in files):
            return True
    return False


def detect_setup(repo: str) -> Optional[str]:
    """Command (needs network) that installs dependencies into the workspace."""
    if os.path.exists(os.path.join(repo, "requirements.txt")):
        # /tmp in the sandbox is a small tmpfs, and `pip install --target` stages
        # everything in TMPDIR first, so keep it on the workspace disk.
        tmp = f"/workspace/{PY_DEPS_DIR}/.tmp"
        return (
            f"mkdir -p {tmp} && TMPDIR={tmp} pip install -q --no-cache-dir "
            f"--target /workspace/{PY_DEPS_DIR} -r requirements.txt > {tmp}.log 2>&1; "
            f"code=$?; tail -5 {tmp}.log; rm -rf {tmp}; exit $code"
        )
    if os.path.exists(os.path.join(repo, "package-lock.json")):
        return "npm ci --ignore-scripts --silent 2>&1 | tail -5"
    return None