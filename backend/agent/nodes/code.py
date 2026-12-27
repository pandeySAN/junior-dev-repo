import os

from agent.context import source_files
from agent.patching import apply_patches
from agent.safety import is_test_path
from agent.state import AgentState
from ml.llm import LLMClient


class CodeNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit
        self.llm = LLMClient()

    async def run(self) -> bool:
        s = self.state
        s.current_node = "code"
        term = [["d", "$ llm code --apply-patches"]]

        context = {
            "issue": s.issue,
            "plan": s.plan,
            "relevant_files": source_files(s),
            "test_files": related_tests(s.repo_path, s.plan.get("files_to_change", [])),
            "repo_path": s.repo_path,
            "iteration": s.iteration,
            "previous_failures": s.test_results.get("failures", []) if s.iteration > 1 else [],
            "steer_notes": s.steer_notes,
        }
        result = await self.llm.generate_code(context)
        s.total_tokens += result.get("tokens", 0)
        s.total_cost += result.get("cost", 0.0)

        patches = result.get("patches", [])
        applied, last_hunk = apply_patches(s, patches, term)

        if applied:
            text = applied[0].get("description") or f"Applied {len(applied)} patch(es)."
        else:
            reasons = [line for colour, line in term if colour == "y"]
            why = result.get("error") or "; ".join(reasons) or "the model returned no patches"
            text = f"Generated code but no patches could be applied: {why}"
            term.append(["y", "warning: no patches applied"])

        await self.emit({
            "node": "code", "kind": "tool" if applied else "bad", "text": text,
            "term_lines": term, "hunk": last_hunk, **s.metrics(),
        })
        return True


def related_tests(repo_path: str, targets: list, limit: int = 1) -> list:
    stems = {os.path.splitext(os.path.basename(t))[0] for t in targets if not is_test_path(t)}
    scored = []
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "venv")]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), repo_path)
            if not name.endswith((".py", ".js", ".ts")) or not is_test_path(rel):
                continue
            with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            score = sum(text.count(stem) for stem in stems)
            if score:
                scored.append((-score, rel))
    return [rel for _, rel in sorted(scored)[:limit]]
