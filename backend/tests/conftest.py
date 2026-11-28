import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_tmp = tempfile.mkdtemp(prefix="jda_test_")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_tmp}/test.db")
os.environ.setdefault("CLASSIFIER_MODEL_PATH", f"{_tmp}/clf.pkl")
os.environ.setdefault("CLASSIFIER_VECTORIZER_PATH", f"{_tmp}/vec.pkl")
os.environ["API_KEY"] = ""
