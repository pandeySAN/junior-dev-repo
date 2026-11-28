import json
from pathlib import Path
from typing import Dict, List, Tuple
from sklearn.pipeline import Pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.metrics import classification_report
import joblib


DATA_PATH = Path(__file__).parent / "data" / "issues.jsonl"
MODEL_DIR = Path(__file__).parent.parent / "models"


def load_training_data() -> Tuple[List[str], List[str]]:
    texts, labels = [], []
    if DATA_PATH.exists():
        with open(DATA_PATH) as f:
            for line in f:
                line = line.strip()
                if line:
                    item = json.loads(line)
                    text = item.get("title", "") + " " + item.get("body", "")
                    texts.append(text.strip())
                    labels.append(item.get("type", "bug"))
    if not texts:
        texts = ["fix null pointer error", "add new feature", "refactor code", "update docs"]
        labels = ["bug", "feature", "refactor", "documentation"]
    return texts, labels


def build_pipeline() -> Pipeline:
    return Pipeline([
        ("tfidf", TfidfVectorizer(
            analyzer="word",
            ngram_range=(1, 2),
            max_features=10000,
            sublinear_tf=True,
            stop_words="english",
            min_df=1,
        )),
        ("clf", LogisticRegression(
            C=5.0,
            max_iter=1000,
            class_weight="balanced",
            random_state=42,
        )),
    ])


def train(eval: bool = True) -> Dict:
    texts, labels = load_training_data()
    pipeline = build_pipeline()

    metrics = {
        "examples": len(texts),
        "cv_accuracy": None,
        "cv_std": None,
    }

    if eval and len(texts) >= 14:
        n_splits = min(5, min(labels.count(c) for c in set(labels)))
        if n_splits >= 2:
            cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
            scores = cross_val_score(pipeline, texts, labels, cv=cv, scoring="accuracy")
            metrics["cv_accuracy"] = round(float(scores.mean()), 4)
            metrics["cv_std"] = round(float(scores.std()), 4)
            print(f"Cross-val accuracy ({n_splits}-fold): {scores.mean():.3f} ± {scores.std():.3f}")

    pipeline.fit(texts, labels)

    if eval:
        preds = pipeline.predict(texts)
        print(classification_report(labels, preds, zero_division=0))

    from config import settings
    model_path = Path(settings.classifier_model_path)
    vec_path = Path(settings.classifier_vectorizer_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, model_path)
    joblib.dump(pipeline.named_steps["tfidf"], vec_path)

    metrics["model_path"] = str(model_path)
    metrics["vectorizer_path"] = str(vec_path)
    metrics["classes"] = [str(c) for c in pipeline.classes_]
    print(f"Model saved to {model_path}")
    print(f"Vectorizer saved to {vec_path}")
    print(f"Classes: {metrics['classes']}")
    print(f"Trained on {len(texts)} examples")
    return metrics


if __name__ == "__main__":
    train()
