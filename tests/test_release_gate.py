"""Local test of the release gate, including a model that must be rejected.

The gate here is the same condition step that is sent to SageMaker.
"""

import json
import random

import pytest
from definition import build_definition
from evaluate import build_report
from local_gate import PLACEHOLDERS, run_gate
from make_synthetic_sample import write
from train import build_model

from dataset import split_requests


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    path = tmp_path_factory.mktemp("data") / "requests.csv"
    write(path)
    return split_requests(path)


def train_and_report(x_train, x_test, y_train, y_test):
    model = build_model()
    model.fit(x_train, y_train)
    return build_report(model, "test", x_test, y_test)


def good_report(**changes):
    metrics = {"macro_f1": 0.97, "min_class_recall": 0.93, "complaints_recall": 0.97}
    support = changes.pop("min_class_support", 150)
    metrics.update(changes)
    return {"multiclass_classification_metrics": {k: {"value": v} for k, v in metrics.items()},
            "data_quality": {"min_class_support": {"value": support}}}


def test_model_trained_on_wrong_labels_is_rejected(data):
    """The failing model: same code, but its training labels were shuffled."""
    x_train, x_test, y_train, y_test = data
    shuffled = list(y_train)
    random.Random(0).shuffle(shuffled)
    report = train_and_report(x_train, x_test, shuffled, y_test)

    next_step, checks = run_gate(report)

    print(json.dumps(checks, indent=2))
    assert next_step == "RejectBelowThreshold"
    failed = {c["criterion"] for c in checks if not c["passed"]}
    assert {"MinimumMacroF1", "MinimumClassRecall", "MinimumComplaintsRecall"} <= failed


def test_properly_trained_model_meets_the_metric_criteria(data):
    _, checks = run_gate(train_and_report(*data))
    metric_checks = [c for c in checks if c["criterion"] != "MinimumClassSupport"]
    assert metric_checks and all(c["passed"] for c in metric_checks)


def test_good_report_is_registered():
    assert run_gate(good_report())[0] == "RegisterCandidate"


@pytest.mark.parametrize("change", [
    {"macro_f1": 0.94}, {"min_class_recall": 0.89}, {"complaints_recall": 0.94}, {"min_class_support": 99},
])
def test_missing_any_single_criterion_is_enough_to_reject(change):
    assert run_gate(good_report(**change))[0] == "RejectBelowThreshold"


def test_registration_is_only_reachable_through_the_gate():
    definition = build_definition(**PLACEHOLDERS)
    assert [s["Name"] for s in definition["Steps"]] == ["TrainModel", "EvaluateModel", "CheckReleaseCriteria"]
    register = definition["Steps"][2]["Arguments"]["IfSteps"][0]
    model_file = register["Arguments"]["InferenceSpecification"]["Containers"][0]["ModelDataUrl"]
    evaluated_file = definition["Steps"][1]["Arguments"]["ProcessingInputs"][0]["S3Input"]["S3Uri"]
    assert model_file == evaluated_file  # the file that was tested is the file that is registered
    assert register["Arguments"]["ModelApprovalStatus"] == "PendingManualApproval"
