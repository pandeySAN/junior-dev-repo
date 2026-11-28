from agent.state import AgentState
from ml.llm import LLMClient


class PlanNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit
        self.llm = LLMClient()

    async def run(self) -> bool:
        s = self.state
        s.current_node = "plan"
        term = []

        term.append(["d", "$ llm plan --issue --files --strategy"])

        context = {
            "issue": s.issue,
            "issue_type": s.issue_type,
            "acceptance_criteria": s.acceptance_criteria,
            "relevant_files": [f["file"] for f in s.relevant_files[:5]],
            "symbols": [sym["signature"] for sym in s.symbols[:5]],
            "steer_notes": s.steer_notes,
        }
        result = await self.llm.generate_plan(context)
        s.plan = result.get("plan", {})
        s.total_tokens += result.get("tokens", 0)
        s.total_cost += result.get("cost", 0.0)

        steps = s.plan.get("steps", [])
        files = s.plan.get("files_to_change", [])
        risk = s.plan.get("risk", "low")

        term.append(["g", f"plan.json saved ({len(steps)} steps, {len(files)} files)"])
        for i, step in enumerate(steps[:3], 1):
            term.append(["", f"  {i}. {step}"])

        text = (
            f"Plan: {'; '.join(steps[:2])}. "
            f"Risk: {risk}."
        )

        await self.emit({
            "node": "plan",
            "kind": "ai",
            "text": text,
            "term_lines": term,
            **s.metrics(),
        })
        return True
