import os
import difflib


def apply_patch_to_file(filepath: str, patch: dict) -> bool:
    if patch.get("new_content") and not os.path.exists(filepath):
        try:
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(patch["new_content"])
            return True
        except Exception:
            return False

    search = patch.get("search", "")
    replace = patch.get("replace", "")

    if not search:
        return False

    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except FileNotFoundError:
        if patch.get("new_content"):
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(patch["new_content"])
            return True
        return False

    if search not in content:
        lines = content.splitlines()
        search_lines = search.strip().splitlines()
        for i in range(len(lines) - len(search_lines) + 1):
            block = "\n".join(lines[i:i+len(search_lines)])
            ratio = difflib.SequenceMatcher(None, block.strip(), search.strip()).ratio()
            if ratio > 0.85:
                new_lines = lines[:i] + replace.splitlines() + lines[i+len(search_lines):]
                trailing = "\n" if content.endswith("\n") else ""
                content = "\n".join(new_lines) + trailing
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                return True
        return False

    new_content = content.replace(search, replace, 1)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(new_content)
    return True


def build_hunk(patch: dict) -> dict:
    search = patch.get("search", "")
    replace = patch.get("replace", "")
    if not search and patch.get("new_content"):
        replace = patch["new_content"]
    lines = []
    for line in search.splitlines():
        lines.append(["r", f"-{line}"])
    for line in replace.splitlines():
        lines.append(["a", f"+{line}"])
    # Count only lines that differ: search/replace blocks also repeat unchanged context.
    additions = deletions = 0
    matcher = difflib.SequenceMatcher(None, search.splitlines(), replace.splitlines(), autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            deletions += i2 - i1
            additions += j2 - j1
    return {
        "file": patch.get("file", ""),
        "description": patch.get("description", ""),
        "lines": lines,
        "additions": additions,
        "deletions": deletions,
    }


def diff_files(original: str, modified: str, filename: str) -> list[dict]:
    hunks = []
    orig_lines = original.splitlines(keepends=True)
    mod_lines = modified.splitlines(keepends=True)
    for group in difflib.SequenceMatcher(None, orig_lines, mod_lines).get_grouped_opcodes(3):
        lines = []
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                for line in orig_lines[i1:i2]:
                    lines.append(["", " " + line.rstrip()])
            elif tag in ("replace", "delete"):
                for line in orig_lines[i1:i2]:
                    lines.append(["r", "-" + line.rstrip()])
                if tag == "replace":
                    for line in mod_lines[j1:j2]:
                        lines.append(["a", "+" + line.rstrip()])
            elif tag == "insert":
                for line in mod_lines[j1:j2]:
                    lines.append(["a", "+" + line.rstrip()])
        hunks.append({"file": filename, "lines": lines})
    return hunks
