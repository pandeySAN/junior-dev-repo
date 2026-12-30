"""Shared, safe patch application for the Code and Debug nodes."""
import ast
import os
from typing import List, Optional, Tuple

from agent.safety import detect_test_tampering, is_protected, normalize_rel, safe_join
from agent.state import AgentState
from config import settings
from ml.patch import apply_patch_to_file, build_hunk


def _read(path: str) -> Optional[bytes]:
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as fh:
        return fh.read()


def _parses(source: Optional[bytes]) -> bool:
    if source is None:
        return True
    try:
        ast.parse(source)
        return True
    except (SyntaxError, ValueError):
        return False


def apply_patches(state: AgentState, patches: List[dict], term: list) -> Tuple[List[dict], Optional[dict]]:
    """Apply LLM patches with path, protection and test-tampering checks.

    Returns (applied_patches, last_hunk). Rejected patches are explained in `term`.
    """
    applied: List[dict] = []
    last_hunk = None
    for patch in patches or []:
        rel = patch.get("file")
        try:
            path = safe_join(state.repo_path, rel)
        except ValueError as exc:
            term.append(["y", f"blocked patch: {exc}"])
            continue
        rel = normalize_rel(rel)
        if is_protected(rel, settings.protected_globs):
            term.append(["y", f"blocked patch: {rel} is a protected path"])
            continue
        reason = detect_test_tampering(rel, patch.get("search", ""), patch.get("replace", ""))
        if reason:
            term.append(["y", f"blocked patch to {rel}: {reason}"])
            continue
        before = _read(path)
        if not apply_patch_to_file(path, patch):
            term.append(["y", f"could not apply patch to {rel} (search text not found)"])
            continue
        # Undo a patch that turns valid Python into a syntax error.
        if rel.endswith(".py") and _parses(before) and not _parses(_read(path)):
            if before is None:
                os.remove(path)
            else:
                with open(path, "wb") as fh:
                    fh.write(before)
            term.append(["y", f"rejected patch to {rel}: it would cause a syntax error"])
            continue
        state.originals.setdefault(rel, before)
        patch = {**patch, "file": rel}
        hunk = build_hunk(patch)
        state.hunks.append(hunk)
        state.changed_lines += hunk["additions"] + hunk["deletions"]
        applied.append(patch)
        last_hunk = hunk
        term.append(["d", f"$ apply_patch {rel}"])
        term.append(["g", f"patched {rel} (+{hunk['additions']} -{hunk['deletions']})"])
    state.patches.extend(applied)
    return applied, last_hunk