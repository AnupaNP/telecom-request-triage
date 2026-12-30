"""Check the AWS account is ready, then write config.env for the other scripts.

It creates nothing in AWS. It checks:
  - which account and region you are using
  - that SageMaker quotas allow one small training job, one evaluation job and one endpoint
  - with --test-model, that the Bedrock model answers one short prompt
"""

import argparse
import re
import sys
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_ID = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
# Cheapest suitable types first. The first with a quota of at least 1 is used.
NEEDS = {
    "TRAINING_INSTANCE_TYPE": ("training job usage", ["ml.t3.large", "ml.m5.large", "ml.c5.xlarge", "ml.m5.xlarge"]),
    "EVALUATION_INSTANCE_TYPE": ("processing job usage", ["ml.t3.medium", "ml.t3.large", "ml.m5.large", "ml.m5.xlarge"]),
    "ENDPOINT_INSTANCE_TYPE": ("endpoint usage", ["ml.t2.medium", "ml.t2.large", "ml.m5.large", "ml.c5.large"]),
}


def read_quotas(session):
    # AWS limits how fast this list can be read, so slow down and retry when told to.
    client = session.client("service-quotas", config=Config(retries={"mode": "adaptive", "total_max_attempts": 12}))
    quotas = {}
    # Default values first, then values applied to this account on top.
    for operation in ("list_aws_default_service_quotas", "list_service_quotas"):
        for page in client.get_paginator(operation).paginate(ServiceCode="sagemaker"):
            quotas.update({q["QuotaName"]: q["Value"] for q in page["Quotas"]})
    return quotas


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--stack", default="telecom-triage")
    parser.add_argument("--model-id", default=DEFAULT_MODEL_ID, help="Bedrock inference profile ID (global.* or us.*)")
    parser.add_argument("--test-model", action="store_true", help="send one short prompt to Bedrock (tiny cost)")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,40}", args.stack):
        parser.error("--stack must be 3-41 lowercase letters, digits or hyphens")
    if not re.fullmatch(r"(global|us)\.[a-z0-9.:-]+", args.model_id):
        parser.error("--model-id must be an inference profile ID starting with global. or us.")

    session = boto3.Session(region_name=args.region)
    try:
        identity = session.client("sts").get_caller_identity()
    except (BotoCoreError, ClientError) as error:
        sys.exit(f"Could not sign in to AWS: {error}")
    print(f"Account: {identity['Account']}   Region: {args.region}")
    if identity["Arn"].endswith(":root"):
        print("WARNING: you are signed in as the root user. Use an IAM admin user instead.")

    settings = {"AWS_REGION": args.region, "ACCOUNT_ID": identity["Account"],
                "PROJECT_STACK": args.stack, "BEDROCK_MODEL_ID": args.model_id}
    ready = True
    print("Reading SageMaker quotas (up to a few minutes)...")
    try:
        quotas = read_quotas(session)
    except (BotoCoreError, ClientError) as error:
        sys.exit(f"Could not read SageMaker quotas: {error}\nWait a minute, then run this again.")
    for setting, (usage, types) in NEEDS.items():
        chosen = next((t for t in types if quotas.get(f"{t} for {usage}", 0) >= 1), None)
        if chosen:
            settings[setting] = chosen
            print(f"OK    {usage}: {chosen}")
        else:
            ready = False
            print(f"STOP  {usage}: no quota. In the Service Quotas console request 1 for '{types[0]} for {usage}'.")

    if args.test_model:
        try:
            session.client("bedrock-runtime").converse(
                modelId=args.model_id, messages=[{"role": "user", "content": [{"text": "Reply with OK"}]}],
                inferenceConfig={"maxTokens": 10})
            print("OK    Bedrock model answered")
        except (BotoCoreError, ClientError) as error:
            ready = False
            print(f"STOP  Bedrock: {error}\n      If it mentions use case details, submit the Anthropic form in "
                  "the Bedrock console (Model catalog) and wait 15 minutes.")

    if not ready:
        print("\nconfig.env was not written. Fix the STOP lines, then run this again.")
        return 1
    (ROOT / "config.env").write_text("".join(f"{k}={v}\n" for k, v in settings.items()), encoding="utf-8")
    print("\nWrote config.env. Next: bash scripts/01_run_pipeline.sh v1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
