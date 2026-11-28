import os
from typing import List, Optional, Tuple
import joblib
import numpy as np
from sklearn.pipeline import Pipeline
from config import settings

LABELS = ["bug", "feature", "refactor", "documentation", "test", "performance", "security"]


class IssueClassifier:
    def __init__(self):
        self._pipeline: Optional[Pipeline] = None
        self._load()

    def _load(self):
        model_path = settings.classifier_model_path
        if os.path.exists(model_path):
            try:
                self._pipeline = joblib.load(model_path)
                return
            except Exception:
                pass
        self._train_default()

    def reload(self):
        self._pipeline = None
        self._load()

    def is_loaded(self) -> bool:
        return self._pipeline is not None

    def classes(self) -> List[str]:
        if self._pipeline is None:
            return LABELS
        return [str(c) for c in self._pipeline.classes_]

    def _train_default(self):
        from ml.training.train_classifier import train
        self._pipeline_metrics = train(eval=False)
        if os.path.exists(settings.classifier_model_path):
            self._pipeline = joblib.load(settings.classifier_model_path)

    def predict(self, text: str) -> Tuple[str, float]:
        if self._pipeline is None:
            return "bug", 0.5
        proba = self._pipeline.predict_proba([text])[0]
        idx = int(np.argmax(proba))
        classes = self._pipeline.classes_
        return str(classes[idx]), float(proba[idx])

    def predict_batch(self, texts: List[str]) -> List[Tuple[str, float]]:
        if not texts or self._pipeline is None:
            return [("bug", 0.5)] * len(texts)
        probas = self._pipeline.predict_proba(texts)
        results = []
        for proba in probas:
            idx = int(np.argmax(proba))
            results.append((str(self._pipeline.classes_[idx]), float(proba[idx])))
        return results
