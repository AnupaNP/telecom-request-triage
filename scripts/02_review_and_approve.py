"""Follow a pipeline run, show the evaluation report, and record a person's decision.

Usage: python3 scripts/02_review_and_approve.py PIPELINE_EXECUTION_ARN
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from local_gate import run_gate  # noqa: E402

FINISHED = {"Succeeded", "Failed", "Stopped"}


def wait_for_run(client, arn):
    seen = {}
    while True:
        steps = client.list_pipeline_execution_steps(
            PipelineExecutionArn=arn, SortOrder="Ascending")["PipelineExecutionSteps"]
        for step in steps:
            if seen.get(step["StepName"]) != step["StepStatus"]:
                seen[step["StepName"]] = step["StepStatus"]
                print(f"  {step['StepName']:<24}{step['StepStatus']}")
        status = client.describe_pipeline_execution(PipelineExecutionArn=arn)["PipelineExecutionStatus"]
        if status in FINISHED:
            return status, steps
        time.sleep(20)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("execution_arn")
    args = parser.parse_args()
    match = re.fullmatch(r"arn:aws[a-z-]*:sagemaker:([a-z0-9-]+):\d{12}:pipeline/[^/]+/execution/[^/]+", args.execution_arn)
    if not match:
        parser.error("Paste the pipeline execution ARN printed by 01_run_pipeline.sh")
    session = boto3.Session(region_name=match.group(1))
    client = session.client("sagemaker")

    print("Pipeline steps:")
    status, steps = wait_for_run(client, args.execution_arn)
    registered = next((s for s in steps if s["StepName"] == "RegisterCandidate" and s["StepStatus"] == "Succeeded"), None)
    if not registered:
        print(f"\nRun finished as {status}. No model was registered, so there is nothing to approve.")
        for step in steps:
            if step.get("FailureReason"):
                print(f"  {step['StepName']}: {step['FailureReason']}")
        return 1

    package_arn = registered["Metadata"]["RegisterModel"]["Arn"]
    package = client.describe_model_package(ModelPackageName=package_arn)
    bucket, key = package["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"].removeprefix("s3://").split("/", 1)
    report = json.loads(session.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read())
    _, checks = run_gate(report)

    print(f"\nModel package: {package_arn}")
    print(f"Release version: {package['CustomerMetadataProperties']['ReleaseVersion']}")
    print(f"Approval status: {package['ModelApprovalStatus']}\n")
    for c in checks:
        print(f"  {'PASS' if c['passed'] else 'FAIL'}  {c['criterion']:<25} actual={c['actual']:.3f}  minimum={c['minimum']}")
    print("\nRecall per team:")
    for name, value in report["per_class_recall"].items():
        print(f"  {name:<14}{value:.3f}")
    routing = report["routing"]
    print(f"\nAt a score threshold of {routing['threshold']}, {routing['auto_routed_share']:.0%} of test "
          "requests are routed automatically. The rest go to a person.")

    decision = input("\nType 'approve' or 'reject' (anything else leaves it pending): ").strip().lower()
    if decision not in {"approve", "reject"}:
        print("Left as pending.")
        return 0
    reason = input("Reason (saved in the registry): ").strip()
    if not reason:
        print("A reason is required. Left as pending.")
        return 1
    client.update_model_package(
        ModelPackageArn=package_arn,
        ModelApprovalStatus="Approved" if decision == "approve" else "Rejected",
        ApprovalDescription=reason[:1024],
    )
    print(f"Recorded: {decision}. Package ARN for the GitHub deployment workflow:\n{package_arn}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
