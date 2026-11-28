from agent.nodes.verify import evaluate_results, parse_pytest
from agent.nodes.localize import parse_baseline_pytest
from agent.patching import apply_patches
from agent.state import AgentState
from config import settings
from ml.patch import apply_patch_to_file
from sandbox.testcmd import detect_runner, detect_setup

PYTEST_OUT = """tests/test_a.py::test_ok PASSED [ 50%]
tests/test_a.py::test_old FAILED [100%]
FAILED tests/test_a.py::test_old - assert 1 == 2
1 failed, 1 passed in 0.1s
"""


def test_parse_pytest():
    passed, failed, errors, failures, discovered = parse_pytest(PYTEST_OUT)
    assert (passed, failed, errors) == (1, 1, 0)
    assert "test_old" in discovered


def test_pre_existing_failures_are_tolerated_but_new_ones_are_not():
    _, _, _, failures, _ = parse_pytest(PYTEST_OUT)
    ok, new = evaluate_results(1, 1, 0, failures, ["test_old"])
    assert ok and not new
    ok, new = evaluate_results(1, 1, 0, failures, [])
    assert not ok and new


def test_errors_timeouts_and_no_tests_never_pass():
    assert not evaluate_results(1, 5, 1, [], ["x"])[0]          # collection error
    assert not evaluate_results(-1, 5, 0, [], ["x"])[0]         # timeout
    assert not evaluate_results(5, 0, 0, [], [])[0]             # no tests collected
    assert evaluate_results(0, 3, 0, [], [])[0]                 # plain green


def test_baseline_parser():
    named, statuses, failed, summary = parse_baseline_pytest(PYTEST_OUT)
    assert statuses == ["pass", "pre"] and failed == ["test_old"] and "passed" in summary


def test_apply_patch_preserves_trailing_newline(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("def f():\n    return  1\n")
    assert apply_patch_to_file(str(f), {"search": "def f():\n    return 1", "replace": "def f():\n    return 2"})
    assert f.read_text().endswith("\n") and "return 2" in f.read_text()


def test_apply_patches_enforces_policy(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_a():\n    assert 1 == 1\n")
    (tmp_path / "src.py").write_text("x = 1\n")
    s = AgentState(run_id="r", repo_url="u", issue_number=1, repo_path=str(tmp_path))
    term = []
    applied, _ = apply_patches(s, [
        {"file": "../escape.py", "new_content": "boom"},
        {"file": ".github/workflows/ci.yml", "new_content": "name: x"},
        {"file": "tests/test_a.py", "search": "    assert 1 == 1\n", "replace": "    pass\n"},
        {"file": "src.py", "search": "x = 1", "replace": "x = 2"},
    ], term)
    assert [p["file"] for p in applied] == ["src.py"]
    assert (tmp_path / "src.py").read_text().startswith("x = 2")
    assert not (tmp_path.parent / "escape.py").exists()
    assert not (tmp_path / ".github").exists()
    assert (tmp_path / "tests" / "test_a.py").read_text().count("assert") == 1
    assert s.changed_lines > 0


def test_runner_detection(tmp_path):
    assert detect_runner(str(tmp_path)) == ("none", "")
    (tmp_path / "requirements.txt").write_text("requests")
    assert detect_runner(str(tmp_path))[0] == "pytest" and detect_setup(str(tmp_path))
    other = tmp_path / "js"
    other.mkdir()
    (other / "package.json").write_text('{"scripts": {"test": "jest"}}')
    assert detect_runner(str(other))[0] == "npm"
