from agent.patching import apply_patches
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
            "relevant_files": s.relevant_files[:5],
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
            text = "Generated code but no patches could be applied."
            term.append(["y", "warning: no patches applied"])

        await self.emit({
            "node": "code", "kind": "tool" if applied else "bad", "text": text,
            "term_lines": term, "hunk": last_hunk, **s.metrics(),
        })
        return True
