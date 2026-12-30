"""Download the Bitext Telco dataset and turn it into data/requests.csv.

Uses only the Python standard library, so it runs anywhere.

Steps:
  1. Find the newest dataset version on Hugging Face and download its CSV.
  2. Remove template placeholders such as {{WEBSITE_URL}}.
  3. Remove duplicates BEFORE the train/test split, so the model is never
     tested on a sentence it already saw in training.
  4. Take the same number of rows from every category.
  5. Record exactly what was used in data/requests.meta.json.
"""

import argparse
import collections
import csv
import hashlib
import io
import json
import random
import re
import urllib.parse
import urllib.request
from pathlib import Path

DATASET = "bitext/Bitext-telco-llm-chatbot-training-dataset"
ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = {"BILLING", "COMPLAINTS", "CONSUMPTION", "CONTACT", "PAYMENT", "SERVICES", "SUBSCRIPTION"}


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "telecom-request-triage"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def download():
    info = json.loads(fetch(f"https://huggingface.co/api/datasets/{DATASET}"))
    files = [f["rfilename"] for f in info["siblings"] if f["rfilename"].lower().endswith(".csv")]
    if len(files) != 1:
        raise SystemExit(
            f"Expected one CSV in the dataset, found {files}. "
            "Download the CSV by hand from the dataset page and pass it with --input."
        )
    revision = info["sha"]
    url = f"https://huggingface.co/datasets/{DATASET}/resolve/{revision}/{urllib.parse.quote(files[0])}"
    return fetch(url).decode("utf-8-sig"), {"file": files[0], "revision": revision}


def clean(text):
    text = re.sub(r"\{\{.*?\}\}", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def duplicate_key(text):
    """Two texts using the same set of words count as duplicates, in any order."""
    return " ".join(sorted(set(re.findall(r"[a-z0-9']+", text.lower()))))


def deduplicate(rows):
    by_key = {}
    conflicts = set()
    for row in rows:
        key = duplicate_key(row["text"])
        if not key:
            continue
        if key in by_key and by_key[key]["label"] != row["label"]:
            conflicts.add(key)  # same words, two different labels: drop both
        by_key.setdefault(key, row)
    return [row for key, row in by_key.items() if key not in conflicts], len(conflicts)


def sample(rows, per_class, seed=42):
    """Take per_class rows from each category, spread evenly over its intents."""
    rng = random.Random(seed)
    groups = collections.defaultdict(lambda: collections.defaultdict(list))
    for row in rows:
        groups[row["label"]][row["intent"]].append(row)
    chosen = []
    for label in sorted(groups):
        intents = [groups[label][name] for name in sorted(groups[label])]
        for bucket in intents:
            rng.shuffle(bucket)
        picked = []
        while len(picked) < per_class and any(intents):
            for bucket in intents:
                if bucket and len(picked) < per_class:
                    picked.append(bucket.pop())
        chosen += picked
    rng.shuffle(chosen)
    return chosen


def prepare(csv_text, per_class):
    raw = [
        {"text": clean(r["instruction"]), "label": r["category"].strip().upper(), "intent": r["intent"].strip()}
        for r in csv.DictReader(io.StringIO(csv_text))
    ]
    found = {r["label"] for r in raw}
    if found != CATEGORIES:
        raise SystemExit(f"Unexpected categories in the download: {sorted(found)}")
    unique, conflicts = deduplicate(raw)
    rows = sample(unique, per_class)
    stats = {
        "rows_downloaded": len(raw),
        "rows_after_duplicate_removal": len(unique),
        "conflicting_texts_dropped": conflicts,
        "rows_used": len(rows),
        "rows_per_category": dict(sorted(collections.Counter(r["label"] for r in rows).items())),
    }
    return rows, stats


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, help="use a CSV you downloaded by hand")
    parser.add_argument("--per-class", type=int, default=600)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "requests.csv")
    args = parser.parse_args()

    if args.input:
        csv_text, source = args.input.read_text(encoding="utf-8-sig"), {"file": args.input.name}
    else:
        csv_text, source = download()
    rows, stats = prepare(csv_text, args.per_class)

    with open(args.output, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["text", "label", "intent"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    meta = {
        "dataset": DATASET,
        "license": "CDLA-Sharing-1.0",
        **source,
        **stats,
        "output_sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
    }
    args.output.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
