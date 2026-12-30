import agent.orchestrator as orch
from agent.patching import apply_patches
from config import settings
from tests.test_orchestrator_and_api import make, stub


async def test_one_edit_per_test_run_and_bad_edits_are_undone(monkeypatch, tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    ran = []

    def editor(name, old, new, mark):
        class Node(stub(name, True, ran)):
            async def run(self):
                ran.append(name)
                apply_patches(self.state, [{"file": "a.py", "search": old, "replace": new}], [])
                self.state.has_unverified_patch = mark
                return True
        return Node

    class Verify(stub("Verify", False, ran)):
        async def run(self):
            ran.append("Verify")
            bad = "x = 3" in (tmp_path / "a.py").read_text()
            self.state.test_results = {"returncode": 1, "failed": 5 if bad else 1, "failures": []}
            return False

    for n in ["Analyze", "Localize", "Plan"]:
        monkeypatch.setattr(orch, f"{n}Node", stub(n))
    monkeypatch.setattr(orch, "CodeNode", editor("Code", "x = 1", "x = 2", False))
    monkeypatch.setattr(orch, "DebugNode", editor("Debug", "x = 2", "x = 3", True))
    monkeypatch.setattr(orch, "VerifyNode", Verify)
    monkeypatch.setattr(settings, "max_iterations", 2)
    state, emit, gate, cancel = make([])
    state.repo_path = str(tmp_path)
    state.baseline_failed = ["t"]
    await orch.AgentOrchestrator(state, emit, gate, cancel).run()
    assert ran == ["Code", "Verify", "Debug", "Verify"]
    assert (tmp_path / "a.py").read_text() == "x = 2\n"
    assert len(state.patches) == 1
