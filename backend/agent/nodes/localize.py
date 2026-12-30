import re
import shutil
import tempfile

from agent.safety import clone_url, parse_repo_url
from agent.state import AgentState
from config import settings
from ml.code_localizer import CodeLocalizer
from sandbox.executor import Git, SandboxExecutor, SandboxUnavailable
from sandbox.testcmd import PY_DEPS_DIR, detect_runner, detect_setup


class LocalizeNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit

    async def _fail(self, text: str, term: list) -> bool:
        s = self.state
        s.failed = True
        s.failure_reason = text
        term.append(["r", text])
        await self.emit({"node": "localize", "kind": "bad", "text": text, "term_lines": term, **s.metrics()})
        return False

    async def run(self) -> bool:
        s = self.state
        s.current_node = "localize"
        term = []

        try:
            SandboxExecutor.check_available()
        except SandboxUnavailable as exc:
            return await self._fail(str(exc), term)

        owner, repo = parse_repo_url(s.repo_url)
        s.repo_path = tempfile.mkdtemp(prefix="jda_")
        git = Git(s.repo_path, settings.github_token)

        term.append(["d", f"$ git clone --depth=1 {owner}/{repo}"])
        code, _, err = await git.run("clone", "--depth=1", "--no-tags", clone_url(owner, repo), ".", auth=True, timeout=180)
        if code != 0:
            shutil.rmtree(s.repo_path, ignore_errors=True)
            return await self._fail("Failed to clone repository: " + (err.strip().splitlines() or ["unknown error"])[-1][:140], term)
        term.append(["g", "clone ok"])

        code, head, err = await git.run("symbolic-ref", "--short", "HEAD")
        if code != 0:
            return await self._fail(
                f"Could not determine default branch: {(err or head or 'unknown error').strip()[:140]}",
                term,
            )
        s.default_branch = head.strip() or "main"
        await git.run("config", "--local", "gc.auto", "0")
        # Keep installed dependencies out of the diff.
        with open(f"{s.repo_path}/.git/info/exclude", "a") as fh:
            fh.write(f"\n{PY_DEPS_DIR}/\nnode_modules/\n__pycache__/\n*.pyc\n")

        # The run id keeps the name unique, so a branch left by an earlier run cannot block the push.
        branch = f"agent/issue-{int(s.issue_number)}-{s.run_id[:8]}"
        term.append(["d", f"$ git checkout -b {branch}"])
        if not await git.ok("checkout", "-b", branch):
            return await self._fail("Could not create working branch.", term)
        s.branch_name = branch

        localizer = CodeLocalizer(s.repo_path)
        issue_text = s.issue["title"] + " " + s.issue["body"]
        ranked = localizer.rank_files(issue_text, top_k=10)
        s.relevant_files = ranked

        term.append(["d", "$ index --tfidf --ast"])
        term.append(["g", f"indexed {localizer.count_files()} files, {localizer.count_symbols()} symbols"])

        if ranked:
            top = ranked[0]
            symbols = localizer.extract_symbols(top["path"])
            s.symbols = symbols
            term.append(["d", f"$ top candidate: {top['file']}"])
            for sym in symbols[:3]:
                term.append(["", f"{top['file']}:{sym['line']}  {sym['signature']}"])
            for sym in symbols[:2]:
                refs = localizer.find_references(sym["name"], exclude_file=top["file"])
                if refs:
                    term.append(["d", f"referenced by {sym['name']}: {', '.join(refs)}"])

        # Environment + baseline test run, all inside the sandbox.
        ex = SandboxExecutor(s.repo_path)
        s.runner, test_cmd = detect_runner(s.repo_path)
        setup = detect_setup(s.repo_path)
        if setup:
            term.append(["d", "$ install dependencies (network enabled for this step only)"])
            code, out, err = await ex.run(setup, timeout=300, network=True)
            if code != 0:
                detail = (out + err).strip().splitlines()[-3:]
                term.extend([["r", line] for line in detail])
                return await self._fail("Dependency install failed: " + (detail[-1][:140] if detail else f"exit code {code}"), term)

        summary, named, statuses, baseline_failed = "", [], [], []
        if test_cmd:
            term.append(["d", f"$ {s.runner} baseline"])
            _, base_lines = await ex.run_lines(test_cmd, timeout=settings.sandbox_timeout)
            out = "\n".join(l[1] for l in base_lines)
            named, statuses, baseline_failed, summary = parse_baseline_pytest(out) if s.runner == "pytest" else ([], [], [], "")
            if summary:
                term.append(["y" if baseline_failed else "g", summary])
            else:
                term.extend(base_lines[-4:])
        else:
            term.append(["y", "no test runner detected: changes cannot be verified automatically"])
        s.named_tests, s.test_statuses, s.baseline_failed = named, statuses, baseline_failed

        text = (
            f"Found {len(ranked)} relevant files. Top: {ranked[0]['file'] if ranked else 'none'}. "
            f"Baseline: {summary or 'no tests run'}."
        )
        await self.emit({
            "node": "localize", "kind": "tool", "text": text, "term_lines": term,
            "branch_name": branch, "named_tests": named,
            "tests": statuses if named else None, **s.metrics(),
        })
        return True


def parse_baseline_pytest(output: str):
    named, statuses, failed_names, summary = [], [], [], ""
    for line in output.splitlines():
        m = re.match(r"^\S+::(\S+)\s+(PASSED|FAILED|ERROR|SKIPPED)", line)
        if m:
            tname, st = m.group(1), m.group(2)
            named.append(tname)
            if st == "PASSED":
                statuses.append("pass")
            elif st in ("FAILED", "ERROR"):
                statuses.append("pre")
                failed_names.append(tname)
            else:
                statuses.append("idle")
        if re.search(r"\d+\s+(passed|failed|error)", line):
            summary = line.strip()
    return named[:8], statuses[:8], failed_names, summary