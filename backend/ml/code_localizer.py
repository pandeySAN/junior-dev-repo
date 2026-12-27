import os
import ast
import re
from pathlib import Path

from agent.safety import is_test_path

NOT_SOURCE_DIRS = {"fixtures", "examples", "benchmarks", "docs"}


def is_source(rel: str) -> bool:
    parts = Path(rel).parts
    return not is_test_path(rel) and not NOT_SOURCE_DIRS.intersection(parts[:-1])


def _phrases(text: str, size: int = 4) -> set:
    words = re.findall(r"[a-z]+", text.lower())
    return {" ".join(words[i:i + size]) for i in range(len(words) - size + 1)}


SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build", ".mypy_cache", ".jda_deps"}
MAX_FILE_BYTES = 500_000
CODE_EXTS = {".py", ".js", ".ts", ".java", ".go", ".rb", ".rs", ".cpp", ".c", ".cs", ".php"}


class CodeLocalizer:
    def __init__(self, repo_path: str):
        self.repo_path = repo_path
        self._files: list[dict] = []
        self._index()

    def _index(self):
        for root, dirs, files in os.walk(self.repo_path):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fname in files:
                ext = Path(fname).suffix.lower()
                if ext in CODE_EXTS:
                    abs_path = os.path.join(root, fname)
                    rel_path = os.path.relpath(abs_path, self.repo_path)
                    try:
                        if os.path.getsize(abs_path) > MAX_FILE_BYTES:
                            continue
                        content = open(abs_path, encoding="utf-8", errors="replace").read()
                        self._files.append({
                            "path": abs_path,
                            "file": rel_path,
                            "content": content,
                        })
                    except Exception:
                        pass

    def count_files(self) -> int:
        return len(self._files)

    def count_symbols(self) -> int:
        total = 0
        for f in self._files:
            if f["file"].endswith(".py"):
                total += len(re.findall(r"^\s*def |^\s*class ", f["content"], re.MULTILINE))
        return total

    def rank_files(self, query: str, top_k: int = 10) -> list[dict]:
        if not self._files:
            return []

        from sklearn.feature_extraction.text import TfidfVectorizer
        import numpy as np

        docs = [f["content"][:100000] for f in self._files]
        try:
            vec = TfidfVectorizer(max_features=5000, stop_words="english", sublinear_tf=True)
            tfidf = vec.fit_transform(docs)
            q_vec = vec.transform([query])
            scores = (tfidf * q_vec.T).toarray().flatten()
        except Exception:
            scores = [0.0] * len(self._files)

        name_boost = []
        query_tokens = set(re.findall(r"\w+", query.lower()))
        for f in self._files:
            fname_tokens = set(re.findall(r"\w+", f["file"].lower()))
            boost = len(query_tokens & fname_tokens) * 0.1
            name_boost.append(boost)

        wanted = _phrases(query)
        final = [
            s + b + 0.2 * min(len(wanted & _phrases(f["content"])), 3)
            for s, b, f in zip(scores, name_boost, self._files)
        ]
        indices = sorted(range(len(final)), key=lambda i: final[i], reverse=True)
        indices = [i for i in indices if is_source(self._files[i]["file"])][:top_k]

        return [
            {**self._files[i], "score": float(final[i])}
            for i in indices
            if final[i] > 0
        ]

    def extract_symbols(self, file_path: str) -> list[dict]:
        try:
            content = open(file_path, encoding="utf-8", errors="replace").read()
        except Exception:
            return []

        symbols = []
        if file_path.endswith(".py"):
            symbols = _extract_python_symbols(content)
        else:
            for m in re.finditer(r"(?:^|\n)\s*(?:function|def|func|public|private|protected)?\s+(\w+)\s*\(", content):
                name = m.group(1)
                line = content[:m.start()].count("\n") + 1
                symbols.append({"name": name, "line": line, "signature": f"{name}()"})

        return symbols[:20]


def _extract_python_symbols(content: str) -> list[dict]:
    symbols = []
    try:
        tree = ast.parse(content)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = [a.arg for a in node.args.args]
                sig = f"def {node.name}({', '.join(args)}):"
                symbols.append({"name": node.name, "line": node.lineno, "signature": sig})
            elif isinstance(node, ast.ClassDef):
                symbols.append({"name": node.name, "line": node.lineno, "signature": f"class {node.name}:"})
    except SyntaxError:
        for m in re.finditer(r"^\s*(?:def|class)\s+(\w+)\s*[\(:]", content, re.MULTILINE):
            line = content[:m.start()].count("\n") + 1
            symbols.append({"name": m.group(1), "line": line, "signature": m.group(0).strip()})
    return symbols


def _find_references(self, name: str, exclude_file: str = "", limit: int = 5) -> list:
    """Files that mention `name` as a whole word (a cheap stand-in for a call graph)."""
    rx = re.compile(r"\b" + re.escape(name) + r"\b")
    hits = []
    for f in self._files:
        if f["file"] != exclude_file and rx.search(f["content"]):
            hits.append(f["file"])
            if len(hits) >= limit:
                break
    return hits


CodeLocalizer.find_references = _find_references
