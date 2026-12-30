"""Train the request classifier. SageMaker runs this inside the training container."""

import os
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from dataset import split_requests

ROOT = Path(__file__).resolve().parents[1]
MODEL_FILE = "request_classifier.joblib"
VERSION_FILE = "model-version.txt"


def build_model():
    # TF-IDF turns words and word pairs into numbers.
    # Logistic regression learns which words point to which team.
    return Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
        ("classifier", LogisticRegression(C=10, max_iter=2000, random_state=42)),
    ])


def save_model(model, version, model_dir):
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_dir / MODEL_FILE)
    # The version travels inside the model archive, so a deployed endpoint can
    # prove which release it is running.
    (model_dir / VERSION_FILE).write_text(f"{version}\n", encoding="utf-8")


def main():
    data_path = Path(os.environ.get("TRIAGE_DATA_PATH", ROOT / "data" / "requests.csv"))
    model_dir = Path(os.environ.get("TRIAGE_MODEL_DIR", ROOT / "artifacts" / "model"))
    version = os.environ.get("TRIAGE_MODEL_VERSION", "local")

    x_train, x_test, y_train, _ = split_requests(data_path)
    model = build_model()
    model.fit(x_train, y_train)
    save_model(model, version, model_dir)
    print(f"Trained version {version} on {len(x_train)} rows; {len(x_test)} rows held back for evaluation")


if __name__ == "__main__":
    main()
