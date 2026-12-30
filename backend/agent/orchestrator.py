import asyncio
import os
import time
from typing import Optional
from agent.state import AgentState
from agent.nodes.analyze import AnalyzeNode
from agent.nodes.localize import LocalizeNode
from agent.nodes.plan import PlanNode
from agent.nodes.code import CodeNode
from agent.nodes.verify import VerifyNode
from agent.nodes.debug import DebugNode
from agent.nodes.review import ReviewNode
from agent.nodes.publish import PublishNode
from agent.safety import Budget, safe_join, tests_missing
from config import settings


class AgentOrchestrator:
    def __init__(
        self,
        state: AgentState,
        emit,
        gate_event: asyncio.Event,
        cancel_token: asyncio.Event,
        pause_event: Optional[asyncio.Event] = None,
        steer_queue: Optional[asyncio.Queue] = None,
    ):
        self.state = state
        self.emit = emit
        self.gate_event = gate_event
        self.cancel_token = cancel_token
        self.pause_event = pause_event
        self.steer_queue = steer_queue

    async def run(self):
        s = self.state

        await self._exec(AnalyzeNode)
        if s.failed or s.cancelled:
            return

        await self._exec(LocalizeNode)
        if s.failed or s.cancelled:
            return

        await self._exec(PlanNode)
        if s.failed or s.cancelled:
            return

        await self._gate()
        if s.cancelled or s.failed:
            return

        passed = False
        best = self._snapshot((False, len(s.baseline_failed)))
        for s.iteration in range(1, settings.max_iterations + 1):
            if not s.has_unverified_patch:
                await self._exec(CodeNode)
                if s.failed or s.cancelled:
                    return

            s.has_unverified_patch = False
            passed = await self._exec(VerifyNode)
            if s.failed or s.cancelled:
                return
            score = self._score()
            if not passed and score > best["score"]:
                await self._restore(best)
            else:
                best = self._snapshot(score)
            if passed:
                if not tests_missing(s.plan, s.acceptance_criteria, s.patches):
                    break
                if s.iteration < settings.max_iterations:
                    await self._request_tests()
                    continue
                break

            if s.iteration < settings.max_iterations:
                await self._exec(DebugNode)
                if s.failed or s.cancelled:
                    return

        if not passed:
            await self._stop(
                f"No acceptable fix after {settings.max_iterations} iterations. "
                "Stopping without opening a PR so a human can take over."
            )
            return

        await self._exec(ReviewNode)
        if s.failed or s.cancelled:
            return

        await self._exec(PublishNode)

    def _score(self):
        r = self.state.test_results
        broken = r.get("returncode", 1) not in (0, 1)
        return broken, r.get("failed", 0) + r.get("errors", 0)

    def _snapshot(self, score):
        s = self.state
        files = {}
        for rel in s.originals:
            path = safe_join(s.repo_path, rel)
            files[rel] = None
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    files[rel] = fh.read()
        return {
            "score": score, "files": files, "patches": len(s.patches),
            "hunks": len(s.hunks), "lines": s.changed_lines,
        }

    async def _restore(self, snap):
        s = self.state
        for rel, original in s.originals.items():
            path = safe_join(s.repo_path, rel)
            content = snap["files"].get(rel, original)
            if content is None:
                if os.path.isfile(path):
                    os.remove(path)
            else:
                with open(path, "wb") as fh:
                    fh.write(content)
        del s.patches[snap["patches"]:]
        del s.hunks[snap["hunks"]:]
        s.changed_lines = snap["lines"]
        note = "The last edits made the tests worse and were undone. The files show the earlier version."
        s.test_results.setdefault("failures", []).insert(0, note)
        await self.emit({
            "node": "verify", "kind": "bad", "text": note,
            "term_lines": [["y", note]], "iteration": s.iteration, **s.metrics(),
        })

    async def _request_tests(self):
        s = self.state
        note = "The plan requires tests but none were added. Add tests for this change in a test file."
        s.test_results["failures"] = [note]
        await self.emit({
            "node": "verify", "kind": "bad", "text": note,
            "term_lines": [["y", note]], "iteration": s.iteration, **s.metrics(),
        })

    def budget(self) -> Budget:
        return Budget(
            settings.max_tokens_per_run, settings.max_cost_per_run,
            settings.max_run_seconds, settings.max_diff_lines,
        )

    async def _stop(self, reason: str):
        """Halt the run and hand it to a human. Never publishes."""
        s = self.state
        s.failed = True
        s.needs_human = True
        s.failure_reason = reason
        await self.emit({
            "node": s.current_node or "plan", "kind": "bad", "text": reason,
            "term_lines": [["r", reason]], "iteration": s.iteration, **s.metrics(),
        })

    async def _drain_steer(self):
        if not self.steer_queue:
            return
        while not self.steer_queue.empty():
            note = self.steer_queue.get_nowait()
            self.state.steer_notes.append(note)
            await self.emit({
                "node": self.state.current_node or "plan",
                "kind": "human",
                "text": note,
                "term_lines": [["y", f"steer: {note}"]],
                **self.state.metrics(),
            })

    async def _wait_if_paused(self):
        if self.pause_event and not self.pause_event.is_set():
            t0 = time.monotonic()
            await asyncio.wait(
                [
                    asyncio.ensure_future(self.pause_event.wait()),
                    asyncio.ensure_future(self.cancel_token.wait()),
                ],
                return_when=asyncio.FIRST_COMPLETED,
            )
            self.state.started_at += time.monotonic() - t0

    async def _exec(self, NodeClass) -> bool:
        await self._wait_if_paused()
        if self.cancel_token.is_set():
            self.state.cancelled = True
            return False
        await self._drain_steer()
        s = self.state
        reason = self.budget().exceeded(s.total_tokens, s.total_cost, s.elapsed(), s.changed_lines)
        if reason:
            await self._stop(f"Stopped: {reason}.")
            return False
        node = NodeClass(self.state, self.emit)
        return await node.run()

    async def _gate(self):
        s = self.state
        s.current_node = "gate"
        await self.emit({
            "node": "gate",
            "kind": "human",
            "text": "Waiting for plan approval.",
            "term_lines": [["y", "paused: needs approval"]],
            "gate": True,
            **s.metrics(),
        })
        t0 = time.monotonic()
        waiters = [
            asyncio.ensure_future(self.gate_event.wait()),
            asyncio.ensure_future(self.cancel_token.wait()),
        ]
        done, pending = await asyncio.wait(
            waiters, timeout=settings.gate_timeout_seconds, return_when=asyncio.FIRST_COMPLETED
        )
        for w in pending:
            w.cancel()
        s.started_at += time.monotonic() - t0  # human think-time is not agent time
        if not done:
            await self._stop("Plan was not approved in time, so the run was abandoned.")
            return
        if self.cancel_token.is_set():
            s.cancelled = True
            return
        if s.failed:
            return
        s.plan_approved = True
        await self.emit({
            "node": "gate",
            "kind": "human",
            "text": "Approved the plan.",
            "term_lines": [["g", "plan approved"]],
            **s.metrics(),
        })
        await self._drain_steer()
