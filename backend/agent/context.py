import os

from agent.safety import safe_join
from ml.code_localizer import is_source


def source_files(state, limit: int = 5) -> list:
    chosen = []
    planned = state.plan.get("files_to_change", [])
    ranked = [f["file"] for f in state.relevant_files]
    for rel in [*planned, *ranked]:
        try:
            path = safe_join(state.repo_path, rel)
        except ValueError:
            continue
        if os.path.isfile(path) and is_source(rel) and rel not in chosen:
            chosen.append(rel)
    return [{"file": rel, "path": os.path.join(state.repo_path, rel)} for rel in chosen[:limit]]
