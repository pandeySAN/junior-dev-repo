from types import SimpleNamespace

from agent.patching import apply_patches
from ml.llm import _whole_files


def test_patch_causing_syntax_error_is_reverted(tmp_path):
    target = tmp_path / "a.py"
    target.write_text("x = 1\n")
    state = SimpleNamespace(repo_path=str(tmp_path), hunks=[], patches=[], changed_lines=0)
    term = []
    applied, _ = apply_patches(state, [{"file": "a.py", "search": "x = 1", "replace": 'x = "oops'}], term)
    assert applied == []
    assert target.read_text() == "x = 1\n"
    assert "syntax error" in term[-1][1]


def test_files_are_never_cut_in_half():
    out = _whole_files([("a.py", "a" * 50), ("b.py", "b" * 500)], 100)
    assert "a" * 50 in out
    assert "bbb" not in out
    assert "do not patch them: b.py" in out