import agent.orchestrator as orch
from agent.nodes.code import related_tests
from agent.safety import tests_missing as missing
from tests.test_orchestrator_and_api import make, stub

PLAN = {"steps": ["Fix detector", "Add unit tests for dunder variables."]}
SOURCE = {"file": "pkg/unused_vars.py", "search": "a", "replace": "b"}
TEST = {"file": "tests/test_x.py", "search": "", "new_content": "def test_x():\n    assert 1\n"}


def test_detects_missing_tests():
    assert missing(PLAN, [], [SOURCE])
    assert not missing(PLAN, [], [SOURCE, TEST])
    assert not missing({"steps": ["Run tests"]}, [], [SOURCE])
    assert missing({}, ["Unit tests are added covering both cases."], [SOURCE])


def test_comment_only_test_edit_does_not_count():
    edit = {"file": "tests/test_x.py", "search": "x = 1", "replace": "x = 1  # tests"}
    assert missing(PLAN, [], [SOURCE, edit])


async def test_orchestrator_sends_run_back_to_code(monkeypatch):
    ran = []
    for n in ["Analyze", "Localize", "Verify", "Debug", "Review", "Publish"]:
        monkeypatch.setattr(orch, f"{n}Node", stub(n, True, ran))

    class Plan(stub("Plan", True, ran)):
        async def run(self):
            self.state.plan = PLAN
            return True

    class Code(stub("Code", True, ran)):
        async def run(self):
            ran.append("Code")
            self.state.patches.append(TEST if ran.count("Code") > 1 else SOURCE)
            return True

    monkeypatch.setattr(orch, "PlanNode", Plan)
    monkeypatch.setattr(orch, "CodeNode", Code)
    state, emit, gate, cancel = make([])
    await orch.AgentOrchestrator(state, emit, gate, cancel).run()
    assert ran.count("Code") == 2 and "Debug" not in ran and ran[-1] == "Publish"


def test_finds_the_related_test_file(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_detectors.py").write_text("from pkg.unused_vars import X")
    (tmp_path / "tests" / "test_other.py").write_text("import os")
    assert related_tests(str(tmp_path), ["pkg/unused_vars.py"]) == ["tests/test_detectors.py"]
