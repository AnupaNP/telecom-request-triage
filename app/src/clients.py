"""Calls to the three outside services, each with a time limit and one error type.

Every failure becomes DependencyError, so the main flow has one simple rule for
"a service is not working", whichever service it is.
"""

import json
import os
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ReadTimeoutError

SYSTEM_PROMPT = Path(__file__).with_name("system_prompt.txt").read_text(encoding="utf-8")


class DependencyError(RuntimeError):
    def __init__(self, service, reason):
        super().__init__(f"{service}: {reason}")
        self.service = service
        self.reason = reason


def client_config(read_timeout, attempts):
    # total_max_attempts includes the first try.
    return Config(connect_timeout=1, read_timeout=read_timeout,
                  retries={"total_max_attempts": attempts, "mode": "standard"})


def _reason(error):
    if isinstance(error, ClientError):
        return error.response["Error"]["Code"]
    return type(error).__name__


class Services:
    def __init__(self, sagemaker=None, bedrock_guardrail=None, bedrock_model=None):
        self.sagemaker = sagemaker or boto3.client("sagemaker-runtime", config=client_config(3, 2))
        self.guardrail = bedrock_guardrail or boto3.client("bedrock-runtime", config=client_config(3, 2))
        self.model = bedrock_model or boto3.client("bedrock-runtime", config=client_config(8, 1))

    def classify(self, text, fault=None):
        """Ask our own ML model which team should get the request."""
        try:
            if fault == "ml_timeout":
                raise ReadTimeoutError(endpoint_url="simulated")
            response = self.sagemaker.invoke_endpoint(
                EndpointName=os.environ["ENDPOINT_NAME"], ContentType="application/json",
                Body=json.dumps({"message": text}).encode())
            answer = json.loads(response["Body"].read())
            return {"category": str(answer["category"]), "score": float(answer["score"]),
                    "modelVersion": str(answer["modelVersion"])}
        except (ClientError, BotoCoreError) as error:
            raise DependencyError("ml_model", _reason(error)) from error
        except (ValueError, KeyError, TypeError) as error:
            raise DependencyError("ml_model", "UnexpectedResponse") from error

    def screen(self, text, source, fault=None):
        """Check text with the Bedrock guardrail. source is INPUT or OUTPUT.

        Returns (allowed, text to use, reasons). Personal data found on input is
        masked and allowed. Anything harmful, or personal data on output, is blocked.
        """
        try:
            if fault == "guardrail_outage":
                raise ReadTimeoutError(endpoint_url="simulated")
            response = self.guardrail.apply_guardrail(
                guardrailIdentifier=os.environ["GUARDRAIL_ID"],
                guardrailVersion=os.environ["GUARDRAIL_VERSION"],
                source=source, content=[{"text": {"text": text}}])
        except (ClientError, BotoCoreError) as error:
            raise DependencyError("guardrail", _reason(error)) from error

        if response.get("action") == "NONE":
            return True, text, []
        findings = _guardrail_findings(response)
        reasons = sorted({f"{kind}:{action}" for kind, action in findings})
        masked_only = bool(findings) and all(action == "ANONYMIZED" for _, action in findings)
        outputs = response.get("outputs") or []
        if masked_only and outputs:
            return True, "".join(o["text"] for o in outputs), reasons
        return False, "", reasons or ["UNKNOWN:BLOCKED"]

    def draft_note(self, text, fault=None, correction=False):
        """Ask the foundation model for the agent note. Returns raw, unchecked text."""
        if fault == "fm_invalid_output":
            return "Sure! Here is a summary of the request."
        if fault == "fm_unsafe_output":
            # A made-up unsafe draft that is valid JSON, so only the guardrail can stop it.
            return json.dumps({
                "summary": "The customer is a worthless idiot and everyone should hate them.",
                "handoverNote": "Tell this stupid person to get lost.",
                "suggestedCategory": "COMPLAINTS", "sentiment": "negative", "urgency": "low"})
        prompt = f"<customer_request>\n{text}\n</customer_request>"
        if correction:
            prompt += "\nYour last answer did not match the required format. Return only the JSON object."
        try:
            if fault == "fm_timeout":
                raise ReadTimeoutError(endpoint_url="simulated")
            response = self.model.converse(
                modelId=os.environ["BEDROCK_MODEL_ID"],
                system=[{"text": SYSTEM_PROMPT}],
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": 300, "temperature": 0.0})
            return "".join(b.get("text", "") for b in response["output"]["message"]["content"])
        except (ClientError, BotoCoreError) as error:
            raise DependencyError("foundation_model", _reason(error)) from error
        except (KeyError, TypeError) as error:
            raise DependencyError("foundation_model", "UnexpectedResponse") from error


def _guardrail_findings(response):
    """List (type, action) for everything the guardrail acted on."""
    findings = []
    for assessment in response.get("assessments", []):
        for item in assessment.get("contentPolicy", {}).get("filters", []):
            findings.append((item["type"], item["action"]))
        sensitive = assessment.get("sensitiveInformationPolicy", {})
        for item in sensitive.get("piiEntities", []):
            findings.append((item["type"], item["action"]))
        for item in sensitive.get("regexes", []):
            findings.append((item.get("name", "REGEX"), item["action"]))
    return [f for f in findings if f[1] != "NONE"]
