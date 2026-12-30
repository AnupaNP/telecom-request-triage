"""Score a trained model on the held-back rows and write evaluation.json.

This script only measures. The pass/fail decision belongs to the pipeline's
condition step, which reads the numbers written here.
"""

import argparse
import json
import tarfile
from pathlib import Path

import joblib
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from dataset import CATEGORIES, split_requests

ROUTING_THRESHOLD = 0.50  # keep in step with MinimumScore in app/template.yaml


def read_archive(path):
    """Load the model and its version from the model.tar.gz made by training."""
    with tarfile.open(path, "r:gz") as archive:
        members = {m.name.removeprefix("./"): m for m in archive.getmembers() if m.isfile()}
        try:
            model_member = members["request_classifier.joblib"]
            version_member = members["model-version.txt"]
        except KeyError as error:
            raise ValueError(f"Model archive is missing {error}") from error
        model = joblib.load(archive.extractfile(model_member))
        version = archive.extractfile(version_member).read().decode().strip()
    return model, version


def build_report(model, version, texts, labels):
    predictions = model.predict(texts)
    scores = model.predict_proba(texts).max(axis=1)
    detail = classification_report(
        labels, predictions, labels=list(CATEGORIES), output_dict=True, zero_division=0
    )
    recalls = {c: detail[c]["recall"] for c in CATEGORIES}
    routed = [i for i, s in enumerate(scores) if s >= ROUTING_THRESHOLD]
    correct = sum(predictions[i] == labels[i] for i in routed)
    return {
        "modelVersion": version,
        "testCount": len(labels),
        "multiclass_classification_metrics": {
            "accuracy": {"value": float(accuracy_score(labels, predictions))},
            "macro_f1": {"value": float(detail["macro avg"]["f1-score"])},
            "min_class_recall": {"value": float(min(recalls.values()))},
            "complaints_recall": {"value": float(recalls["COMPLAINTS"])},
        },
        "data_quality": {
            "min_class_support": {"value": int(min(detail[c]["support"] for c in CATEGORIES))}
        },
        "per_class_recall": recalls,
        "routing": {
            "threshold": ROUTING_THRESHOLD,
            "auto_routed_share": len(routed) / len(labels),
            "accuracy_when_auto_routed": correct / len(routed) if routed else None,
        },
        "confusion_matrix": {
            "labels": list(CATEGORIES),
            "rows_actual_columns_predicted":
                confusion_matrix(labels, predictions, labels=list(CATEGORIES)).tolist(),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    model, version = read_archive(args.model)
    _, texts, _, labels = split_requests(args.data)
    report = build_report(model, version, texts, labels)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
