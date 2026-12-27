import agent.nodes.verify as verify
from agent.context import source_files
from agent.state import AgentState
from ml.code_localizer import CodeLocalizer


def repo(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "pkg" / "report.py").write_text('MSG = "value is assigned but never used"\n')
    (tmp_path / "tests" / "fixtures" / "sample.py").write_text("nonlocal nonlocal assigned never used\n")
    return str(tmp_path)


def test_ranking_returns_source_files_only(tmp_path):
    ranked = CodeLocalizer(repo(tmp_path)).rank_files("nonlocal value is assigned but never used")
    assert [f["file"] for f in ranked] == ["pkg/report.py"]


def test_planned_files_come_first_and_bad_paths_are_dropped(tmp_path):
    state = AgentState(run_id="r", repo_url="u", issue_number=1, repo_path=repo(tmp_path))
    state.plan = {"files_to_change": ["pkg/report.py", "missing.py", "../x.py", "tests/fixtures/sample.py"]}
    assert [f["file"] for f in source_files(state)] == ["pkg/report.py"]


async def test_green_tests_without_a_source_change_are_rejected(monkeypatch, tmp_path):
    class Sandbox:
        def __init__(self, cwd):
            pass

        async def run_lines(self, cmd, timeout=None):
            return 0, [["", "3 passed in 0.1s"]]

    monkeypatch.setattr(verify, "SandboxExecutor", Sandbox)
    monkeypatch.setattr(verify, "detect_runner", lambda path: ("pytest", "pytest"))

    async def emit(event):
        pass

    state = AgentState(run_id="r", repo_url="u", issue_number=1, repo_path=str(tmp_path))
    state.patches = [{"file": "tests/test_a.py"}]
    assert not await verify.VerifyNode(state, emit).run()
    state.patches.append({"file": "pkg/report.py"})
    assert await verify.VerifyNode(state, emit).run()
