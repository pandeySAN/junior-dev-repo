import re

from agent.safety import is_test_path
from agent.state import AgentState
from config import settings
from sandbox.executor import SandboxExecutor
from sandbox.testcmd import detect_runner


class VerifyNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit

    async def run(self) -> bool:
        s = self.state
        s.current_node = "verify"
        term = []

        runner, cmd = detect_runner(s.repo_path)
        if not cmd:
            s.failed = True
            s.needs_human = True
            s.failure_reason = "No test runner detected, so the change cannot be verified automatically."
            await self.emit({
                "node": "verify", "kind": "bad", "text": s.failure_reason,
                "term_lines": [["y", s.failure_reason]], "iteration": s.iteration, **s.metrics(),
            })
            return False

        ex = SandboxExecutor(s.repo_path)
        term.append(["d", f"$ {runner} tests (sandboxed)"])
        code, lines = await ex.run_lines(cmd, timeout=settings.sandbox_timeout)
        term.extend(lines[-15:])
        output = "\n".join(l[1] for l in lines)

        if runner == "pytest":
            passed_count, failed_count, error_count, failures, discovered = parse_pytest(output)
        else:
            passed_count = failed_count = error_count = 0
            failures = [] if code == 0 else [f"{runner} exited with code {code}"]
            discovered = []

        s.test_results = {
            "passed": passed_count, "failed": failed_count, "errors": error_count,
            "failures": failures, "output": output, "returncode": code,
        }

        failing = [m.group(1) for f in failures if (m := re.search(r"::([^\s]+)", f))]
        s.named_tests = list(dict.fromkeys([*failing, *s.named_tests, *discovered]))[:8]
        s.test_statuses = [
            ("pre" if t in s.baseline_failed else "fail") if any(t in f for f in failures)
            else ("pass" if passed_count > 0 else "idle")
            for t in s.named_tests
        ]

        all_passed, new_failures = evaluate_results(
            code, passed_count, error_count, failures, s.baseline_failed, runner
        )

        unchanged = all_passed and all(is_test_path(p.get("file", "")) for p in s.patches)
        if unchanged:
            all_passed = False
            s.test_results["failures"] = ["No source code was changed. Fix the bug in a source file."]

        if unchanged:
            text = "No source code was changed, so passing tests prove nothing."
            kind = "bad"
        elif all_passed:
            extra = f", {len(s.baseline_failed)} pre-existing failure unchanged" if s.baseline_failed and code != 0 else ""
            text = f"All green: {passed_count} passed{extra}." if runner == "pytest" else "Test command succeeded."
            kind = "ok"
        else:
            detail = new_failures[0][:80] if new_failures else (f"exit code {code}")
            text = f"Tests failed: {passed_count} passed, {failed_count} failed, {error_count} errors. {detail}"
            kind = "bad"

        await self.emit({
            "node": "verify", "kind": kind, "text": text, "term_lines": term,
            "named_tests": s.named_tests, "tests": s.test_statuses,
            "iteration": s.iteration, **s.metrics(),
        })
        return all_passed


def evaluate_results(code, passed, errors, failures, baseline_failed, runner="pytest"):
    """Decide whether the run is acceptable. Only failures that already existed
    before the agent touched anything are tolerated; collection errors, timeouts
    and crashes are never tolerated."""
    if code == 0:
        return True, []
    new_failures = [
        f for f in failures
        if not any(re.search(rf"::{re.escape(b)}(?!\S)", f) for b in baseline_failed)
    ]
    if runner != "pytest":
        return False, new_failures
    if code in (-1, 127) or errors > 0:
        return False, new_failures or ["errors during collection or execution"]
    return (not new_failures and passed > 0 and bool(baseline_failed)), new_failures


def parse_pytest(output: str):
    passed = failed = errors = 0
    failures, discovered = [], []
    for line in output.splitlines():
        tm = re.match(r"^\S+::(\S+)\s+(PASSED|FAILED|ERROR|SKIPPED)", line)
        if tm:
            discovered.append(tm.group(1))
        m = re.search(r"(\d+) passed", line)
        if m:
            passed = int(m.group(1))
        m = re.search(r"(\d+) failed", line)
        if m:
            failed = int(m.group(1))
        m = re.search(r"(\d+) errors?", line)
        if m:
            errors = int(m.group(1))
        if "FAILED" in line or re.search(r"::\S+\s+ERROR", line):
            failures.append(line.strip())
    return passed, failed, errors, failures, discovered
