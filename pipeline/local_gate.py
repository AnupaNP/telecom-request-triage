"""Run the pipeline's gate on this computer, without AWS.

It reads the same condition step that is sent to SageMaker and applies it to an
evaluation.json file. So the local test and the cloud pipeline share one set of
rules, and cannot drift apart.

Usage: python pipeline/local_gate.py evaluation.json
Exit code: 0 = would be registered, 1 = would be rejected
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from definition import build_definition  # noqa: E402

PLACEHOLDERS = dict.fromkeys(
    ("bucket", "dataset_uri", "training_image", "serving_image", "job_role", "package_group",
     "version", "training_type", "evaluation_type", "serving_type"), "local")


def _read_metric(report, path):
    value = report
    for key in path.split("."):
        value = value[key]
    return value


def run_gate(report, definition=None):
    """Return (next step name, list of checks)."""
    definition = definition or build_definition(**PLACEHOLDERS)
    parameters = {p["Name"]: p["DefaultValue"] for p in definition["Parameters"]}
    gate = next(s for s in definition["Steps"] if s["Type"] == "Condition")["Arguments"]
    checks = []
    for condition in gate["Conditions"]:
        if condition["Type"] != "GreaterThanOrEqualTo":
            raise ValueError(f"Unsupported condition {condition['Type']}")
        name = condition["RightValue"]["Get"].removeprefix("Parameters.")
        actual = _read_metric(report, condition["LeftValue"]["Std:JsonGet"]["Path"])
        checks.append({"criterion": name, "actual": actual, "minimum": parameters[name],
                       "passed": actual >= parameters[name]})
    branch = "IfSteps" if all(c["passed"] for c in checks) else "ElseSteps"
    return gate[branch][0]["Name"], checks


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    next_step, checks = run_gate(json.loads(args.report.read_text(encoding="utf-8")))
    for c in checks:
        print(f"{'PASS' if c['passed'] else 'FAIL'}  {c['criterion']:<25} actual={c['actual']:.3f}  minimum={c['minimum']}")
    print(f"Next pipeline step: {next_step}")
    return 0 if next_step == "RegisterCandidate" else 1


if __name__ == "__main__":
    sys.exit(main())
