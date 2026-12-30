"""Prove two things about the live endpoint:
  1. a call signed with AWS credentials works, and shows which model version answered
  2. the same call without a signature is refused

Usage: python3 scripts/04_verify_inference.py ["text to classify"]
"""

import json
import sys
import urllib.error
import urllib.request

import boto3

from settings import load_settings


def main():
    settings = load_settings()
    region, endpoint = settings["AWS_REGION"], settings["PROJECT_STACK"]
    text = sys.argv[1] if len(sys.argv) > 1 else "the signal in my village has been terrible for a week"
    body = json.dumps({"message": text}).encode()

    print(f"Endpoint: {endpoint}\nText: {text}\n")
    response = boto3.client("sagemaker-runtime", region_name=region).invoke_endpoint(
        EndpointName=endpoint, ContentType="application/json", Body=body)
    print("1. Signed call   -> HTTP", response["ResponseMetadata"]["HTTPStatusCode"])
    print("  ", response["Body"].read().decode())

    request = urllib.request.Request(
        f"https://runtime.sagemaker.{region}.amazonaws.com/endpoints/{endpoint}/invocations",
        data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as answer:
            sys.exit(f"2. Unsigned call -> HTTP {answer.status}. This should have been refused!")
    except urllib.error.HTTPError as error:
        print(f"2. Unsigned call -> HTTP {error.code} (refused)")
        print("  ", error.read().decode()[:200])
        if error.code not in (401, 403):
            sys.exit("Refused for an unexpected reason.")


if __name__ == "__main__":
    main()
