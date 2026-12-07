import argparse
from pathlib import Path
import pandas as pd
from joblib import dump
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "datasets" / "synthetic_training.csv"
MODELS = ROOT / "models"


def train(target):
    if not DATA.exists():
        raise FileNotFoundError(DATA)
    frame = pd.read_csv(DATA)
    if target not in ("urgency", "category"):
        raise ValueError("target must be urgency or category")
    label = target if target == "urgency" else "category"
    counts = frame[label].value_counts()
    if target == "urgency" and counts.min() < 2:
        raise RuntimeError("Training set has a class with fewer than two rows")
    if counts.min() >= 2:
        train_text, test_text, train_label, test_label = train_test_split(
            frame["text"],
            frame[label],
            test_size=0.25,
            random_state=42,
            stratify=frame[label],
        )
    else:
        train_text, test_text, train_label, test_label = train_test_split(
            frame["text"],
            frame[label],
            test_size=0.25,
            random_state=42,
        )
    model = Pipeline([
        ("tfidf", TfidfVectorizer(stop_words="english", ngram_range=(1, 2))),
        ("classifier", LogisticRegression(max_iter=1000, class_weight="balanced")),
    ])
    model.fit(train_text, train_label)
    predictions = model.predict(test_text)
    report = classification_report(test_label, predictions, zero_division=0)
    MODELS.mkdir(parents=True, exist_ok=True)
    dump({"model": model, "version": f"{target}-v1-synthetic"}, MODELS / f"{target}.joblib")
    print(report)
    print(f"Saved {MODELS / (target + '.joblib')}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=("urgency", "category"))
    args = parser.parse_args()
    train(args.target)
