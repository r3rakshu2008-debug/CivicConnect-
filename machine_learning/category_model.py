from pathlib import Path
from joblib import load


class CategoryModel:
    CATEGORIES = (
        "Road Damage",
        "Water Supply",
        "Garbage Disposal",
        "Drainage Problems",
        "Streetlight Issues",
        "Public Sanitation",
        "Traffic and Public Infrastructure",
        "Environmental Problems",
        "Public Safety Infrastructure",
        "Other",
    )

    KEYWORDS = {
        "Road Damage": ("pothole", "road", "pavement", "footpath", "bridge"),
        "Water Supply": ("water", "pipe", "pipeline", "tap", "supply"),
        "Garbage Disposal": ("garbage", "trash", "waste", "rubbish", "bin"),
        "Drainage Problems": ("drain", "sewer", "overflow", "flood"),
        "Streetlight Issues": ("streetlight", "lamp", "pole", "street light"),
        "Public Sanitation": ("toilet", "restroom", "public toilet", "sanitation"),
        "Traffic and Public Infrastructure": ("traffic", "signal", "crossing", "road sign"),
        "Environmental Problems": ("pollution", "smoke", "air", "noise", "illegal burning"),
        "Public Safety Infrastructure": ("fire", "electrical", "wire", "collapse", "trapped"),
    }

    def __init__(self):
        self.model_version = "category-v1-synthetic"
        self.model = None
        path = Path(__file__).with_name("models") / "category.joblib"
        if path.exists():
            try:
                payload = load(path)
                self.model = payload["model"]
                self.model_version = payload["version"]
            except Exception:
                pass

    def predict(self, text):
        if self.model is not None:
            category = str(self.model.predict([text])[0])
            confidence = 0.55
            try:
                confidence = float(max(self.model.predict_proba([text])[0]))
            except Exception:
                pass
            return {
                "category": category,
                "confidence": round(confidence, 4),
                "model_version": self.model_version,
            }

        value = text.lower()
        scores = {}
        for category, terms in self.KEYWORDS.items():
            scores[category] = sum(term in value for term in terms)
        category = max(scores, key=scores.get)
        if scores[category] == 0:
            category = "Other"
            confidence = 0.50
        else:
            confidence = min(0.90, 0.60 + 0.10 * scores[category])
        return {
            "category": category,
            "confidence": round(confidence, 4),
            "model_version": self.model_version,
        }
