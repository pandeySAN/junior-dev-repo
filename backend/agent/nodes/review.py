import shutil

from agent.safety import is_test_path, normalize_rel, scan_diff_for_secrets, tests_missing
from agent.state import AgentState
from config import settings
from ml.llm import LLMClient
from sandbox.executor import Git


class ReviewNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit
        self.llm = LLMClient()

    async def run(self) -> bool:
        s = self.state
        s.current_node = "review"
        term = []
        git = Git(s.repo_path)

        # Stage everything (including new files) so the diff is complete.
        await git.run("add", "-A")
        _, stat, _ = await git.run("diff", "--cached", "--stat")
        term.append(["d", "$ git diff --cached --stat"])
        term.extend([["", l] for l in stat.splitlines()[:6]])
        _, diff_text, _ = await git.run("diff", "--cached")

        notes = []
        if not diff_text.strip():
            s.failed = True
            s.needs_human = True
            s.failure_reason = "The agent finished without changing any files."
            await self.emit({
                "node": "review", "kind": "bad", "text": s.failure_reason,
                "term_lines": term + [["r", s.failure_reason]], **s.metrics(),
            })
            return False

        secrets = scan_diff_for_secrets(diff_text)
        if secrets:
            term.append(["r", "secret scan: " + ", ".join(secrets)])
            notes.append("Possible secrets in diff: " + ", ".join(secrets))
        else:
            term.append(["g", "secret scan: clean"])

        if shutil.which("semgrep"):
            code, out, _ = await _run_semgrep(s.repo_path)
            if code == 0:
                term.append(["g", "semgrep: 0 findings"])
            else:
                term.append(["y", "semgrep reported findings or failed"])
                notes.append("Static analysis (semgrep) reported findings.")
        else:
            term.append(["y", "semgrep not installed: static analysis skipped"])

        term.append(["g", f"scope check: {len(s.patches)} patches, {s.changed_lines} lines changed"])

        result = await self.llm.review({"diff": diff_text, "criteria": s.acceptance_criteria})
        s.review = result
        s.total_tokens += result.get("tokens", 0)
        s.total_cost += result.get("cost", 0.0)

        confidence = float(result.get("confidence", 0.0) or 0.0)
        notes += [f"Reviewer: {i}" for i in result.get("issues", [])]
        notes += [f"Security: {i}" for i in result.get("security_findings", [])]
        if tests_missing(s.plan, s.acceptance_criteria, s.patches):
            notes.append("Tests were required but none were added.")
        planned = {normalize_rel(p) for p in s.plan.get("files_to_change", [])}
        extra = sorted({p["file"] for p in s.patches if not is_test_path(p["file"])} - planned)
        if planned and extra:
            notes.append("Edited files outside the approved plan: " + ", ".join(extra))
        s.review_notes = notes
        s.draft_pr = bool(notes) or confidence < settings.min_review_confidence
        if s.draft_pr:
            term.append(["y", "PR will be opened as a draft for human review"])

        summary = result.get("summary", "No summary.")
        text = f"Reviewer: {summary} Confidence {confidence:.2f}."
        if s.draft_pr:
            text += " Opening as draft."
        await self.emit({
            "node": "review", "kind": "ai" if not s.draft_pr else "bad", "text": text,
            "term_lines": term, **s.metrics(),
        })
        return True


async def _run_semgrep(path: str):
    from sandbox.executor import _exec, scrubbed_env
    return await _exec(["semgrep", "--quiet", "--error", "--config=auto", "."], path, scrubbed_env(), 120)
