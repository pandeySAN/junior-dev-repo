from agent.context import source_files
from agent.patching import apply_patches
from agent.state import AgentState
from ml.llm import LLMClient


class DebugNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit
        self.llm = LLMClient()

    async def run(self) -> bool:
        s = self.state
        s.current_node = "debug"
        term = [["d", "$ llm debug --analyze-failures"]]

        context = {
            "issue": s.issue, "plan": s.plan, "test_results": s.test_results,
            "repo_path": s.repo_path, "relevant_files": source_files(s),
            "iteration": s.iteration, "steer_notes": s.steer_notes,
        }
        result = await self.llm.debug(context)
        s.total_tokens += result.get("tokens", 0)
        s.total_cost += result.get("cost", 0.0)

        cause = result.get("cause", "Unknown root cause.")
        fix = result.get("fix", "")
        applied, last_hunk = apply_patches(s, result.get("patches", []), term)
        s.has_unverified_patch = bool(applied)
        if not applied:
            term.append(["y", "debug produced no applicable patch"])

        await self.emit({
            "node": "debug", "kind": "ai", "text": f"Cause: {cause} {fix}".strip(),
            "term_lines": term, "hunk": last_hunk, "iteration": s.iteration, **s.metrics(),
        })
        return True
