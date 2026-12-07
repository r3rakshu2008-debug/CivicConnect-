from pathlib import Path
from joblib import dump, load
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion
from sklearn.linear_model import LogisticRegression


class UrgencyModel:
    def __init__(self):
        self.model_version = "urgency-v1-synthetic"
        self.model = None
        path = Path(__file__).with_name("models") / "urgency.joblib"
        if path.exists():
            try:
                payload = load(path)
                self.model = payload["model"]
                self.model_version = payload["version"]
            except Exception:
                self.model = None

    def predict(self, text):
        if self.model is not None:
            prediction = str(self.model.predict([text])[0])
            confidence = 0.5
            try:
                if hasattr(self.model, "predict_proba"):
                    confidence = float(max(self.model.predict_proba([text])[0]))
            except Exception:
                pass
        else:
            prediction, confidence = self._rule_based(text)
        low_confidence = confidence < 0.55
        return {
            "urgency": prediction,
            "confidence": round(confidence, 4),
            "model_version": self.model_version,
            "requires_review": low_confidence,
        }

    def _rule_based(self, text):
        value = text.lower()
        high_terms = ("collapse", "trapped", "fire", "live wire", "burst", "contaminated", "emergency")
        low_terms = ("minor", "small", "dripping", "flickering", "cosmetic")
        if any(term in value for term in high_terms):
            return "High", 0.82
        if any(term in value for term in low_terms):
            return "Low", 0.76
        return "Moderate", 0.58
