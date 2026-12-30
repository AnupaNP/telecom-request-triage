"""Load the request data and make one fixed train/test split.

Training and evaluation both import this file, so they always agree on which
rows are held back for testing.
"""

import csv

from sklearn.model_selection import train_test_split

# The 7 Bitext Telco categories. Each one is a contact-centre team.
CATEGORIES = (
    "BILLING", "COMPLAINTS", "CONSUMPTION", "CONTACT",
    "PAYMENT", "SERVICES", "SUBSCRIPTION",
)


def load_rows(path):
    with open(path, newline="", encoding="utf-8") as handle:
        rows = [(r["text"].strip(), r["label"].strip()) for r in csv.DictReader(handle)]
    if any(not text for text, _ in rows):
        raise ValueError("Data contains an empty text")
    labels = {label for _, label in rows}
    if labels != set(CATEGORIES):
        raise ValueError(f"Expected the 7 known categories, found {sorted(labels)}")
    return rows


def split_requests(path):
    """Return X_train, X_test, y_train, y_test with 25% held back for testing."""
    rows = load_rows(path)
    texts = [text for text, _ in rows]
    labels = [label for _, label in rows]
    # stratify keeps the category mix equal in both halves.
    # random_state makes the split identical on every run.
    return train_test_split(texts, labels, test_size=0.25, random_state=42, stratify=labels)
