"""Send a test request to the deployed API and print the parts that matter.

Usage:
  python3 scripts/06_call_api.py normal
  python3 scripts/06_call_api.py pii
  python3 scripts/06_call_api.py unsure
  python3 scripts/06_call_api.py normal --simulate fm_timeout
  python3 scripts/06_call_api.py normal --unsigned
  python3 scripts/06_call_api.py --text "your own words"
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

from settings import load_settings

CASES = json.loads((Path(__file__).resolve().parents[1] / "data" / "test_cases.json").read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("case", nargs="?", choices=sorted(CASES))
    parser.add_argument("--text")
    parser.add_argument("--simulate", help="ml_timeout, guardrail_outage, fm_timeout, fm_invalid_output, fm_unsafe_output")
    parser.add_argument("--unsigned", action="store_true", help="leave out the AWS signature")
    args = parser.parse_args()
    if bool(args.case) == bool(args.text):
        parser.error("give a case name or --text")

    settings = load_settings()
    session = boto3.Session(region_name=settings["AWS_REGION"])
    stack = session.client("cloudformation").describe_stacks(StackName=settings["PROJECT_STACK"] + "-app")["Stacks"][0]
    url = next(o["OutputValue"] for o in stack["Outputs"] if o["OutputKey"] == "ApiUrl") + "/requests"
    message = args.text or CASES[args.case]["message"]
    body = json.dumps({"message": message, "channel": "web"})
    headers = {"Content-Type": "application/json"}
    if args.simulate:
        headers["X-Simulate-Fault"] = args.simulate
    if not args.unsigned:
        request = AWSRequest("POST", url, data=body, headers=headers)
        SigV4Auth(session.get_credentials().get_frozen_credentials(), "execute-api", settings["AWS_REGION"]).add_auth(request)
        headers = dict(request.headers)

    print(f"Customer wrote:\n  {message}\n")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body.encode(), headers), timeout=35) as response:
            status, answer = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        print(f"HTTP {error.code}: {error.read().decode()}")
        return 0 if args.unsigned and error.code == 403 else 1
    print(f"HTTP {status}")
    print(json.dumps(answer, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
