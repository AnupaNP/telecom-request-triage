"""Triage API: one customer request in, one safe routing decision out.

Order of work:
  1. redact personal data in our own code
  2. ML model picks the team
  3. guardrail screens the text (masks leftover personal data, blocks harmful input)
  4. foundation model drafts a note for the agent
  5. code validates the note, then the guardrail screens it
  6. save and return the result

Safety rule: routing never depends on the foundation model. If any check or
service fails, the request still reaches a person, with a plain fixed message
in place of the AI note.
"""

import json
import os
import time
import uuid
from decimal import Decimal

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from clients import DependencyError, Services, client_config
from redaction import redact
from validation import CATEGORIES, InvalidOutput, validate_output

MAX_CHARS = 2000
MANUAL_REVIEW = "MANUAL_REVIEW"
FAULTS = {"ml_timeout", "guardrail_outage", "fm_timeout", "fm_invalid_output", "fm_unsafe_output"}
RETENTION_SECONDS = 7 * 24 * 3600
# Time (ms) that must be left before starting a step. API Gateway gives up at 29 s,
# so we stop calling services while there is still time to answer properly.
SCREEN_BUDGET_MS = 10_500
DRAFT_BUDGET_MS = 10_000 + SCREEN_BUDGET_MS  # the draft must still be screened

_services = None
_table = None


def log(event, **fields):
    # Never log request text or model text, only counts, codes and IDs.
    print(json.dumps({"event": event, **fields}, default=str))


def respond(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(body, default=lambda v: float(v) if isinstance(v, Decimal) else str(v))}


def fallback_note(status, reason):
    return {"status": status, "reason": reason,
            "summary": "No AI summary for this request. Please read the request text before replying."}


def classify(services, text, fault):
    """Return (classification or None, queue, reasons a person should check)."""
    try:
        result = services.classify(text, fault)
    except DependencyError as error:
        log("dependency_failed", service=error.service, reason=error.reason)
        return None, MANUAL_REVIEW, ["ml_model_unavailable"]
    if result["category"] not in CATEGORIES:
        log("dependency_failed", service="ml_model", reason="UnknownCategory")
        return None, MANUAL_REVIEW, ["ml_model_unavailable"]
    if result["score"] < float(os.environ["MINIMUM_SCORE"]):
        return result, MANUAL_REVIEW, ["low_confidence"]
    return result, result["category"], []


def write_note(services, text, fault, remaining_ms):
    """Return (note for the agent, exact text the foundation model received or None)."""
    sent = None
    try:
        if remaining_ms() < SCREEN_BUDGET_MS:
            raise DependencyError("time_budget", "OutOfTime")
        allowed, screened, reasons = services.screen(text, "INPUT", fault)
        if not allowed:
            log("input_blocked", reasons=reasons)
            return fallback_note("BLOCKED_INPUT", ", ".join(reasons)), None

        note, problem = None, ""
        for attempt in (1, 2):  # one retry, only if there is time for it
            if remaining_ms() < DRAFT_BUDGET_MS:
                raise DependencyError("time_budget", "OutOfTime")
            sent = screened
            try:
                raw = services.draft_note(screened, fault, correction=bool(problem))
            except DependencyError as error:
                if attempt == 2 or remaining_ms() < DRAFT_BUDGET_MS:
                    raise
                log("retrying", service=error.service, reason=error.reason)
                continue
            try:
                note = validate_output(raw)
                break
            except InvalidOutput as error:
                log("output_invalid", attempt=attempt, reason=str(error))
                problem = str(error)
        if note is None:
            return fallback_note("INVALID_OUTPUT", problem), sent

        allowed, _, reasons = services.screen(f"{note['summary']}\n{note['handoverNote']}", "OUTPUT", fault)
        # On output even masked personal data means something leaked, so it is dropped too.
        if not allowed or reasons:
            log("output_blocked", reasons=reasons)
            return fallback_note("BLOCKED_OUTPUT", ", ".join(reasons)), sent
        return {"status": "OK", **note}, sent
    except DependencyError as error:
        log("dependency_failed", service=error.service, reason=error.reason)
        return fallback_note("UNAVAILABLE", f"{error.service}: {error.reason}"), sent


def triage(message, channel, fault, services, remaining_ms):
    safe_text, removed = redact(message)
    classification, queue, review_reasons = classify(services, safe_text, fault)
    note, sent = write_note(services, safe_text, fault, remaining_ms)
    if note["status"] != "OK":
        review_reasons.append(f"ai_note_{note['status'].lower()}")
    elif classification and note["suggestedCategory"] != classification["category"]:
        review_reasons.append("models_disagree")
    return {
        "requestId": f"req-{uuid.uuid4()}",
        "channel": channel,
        "queue": queue,
        "needsHumanReview": bool(review_reasons),
        "reviewReasons": review_reasons,
        "classification": classification,
        "aiNote": note,
        "privacy": {"removedByCode": removed, "textSentToFoundationModel": sent},
        # The saved copy is the most masked version we have: the guardrail also hides addresses.
        "redactedText": sent or safe_text,
    }


def parse_request(event):
    try:
        body = json.loads(event.get("body") or "")
    except (TypeError, ValueError) as error:
        raise ValueError("body must be valid JSON") from error
    if not isinstance(body, dict):
        raise ValueError("body must be a JSON object")
    message = body.get("message")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("message must be a non-empty string")
    if len(message) > MAX_CHARS:
        raise ValueError(f"message must be at most {MAX_CHARS} characters")
    channel = body.get("channel", "web")
    if channel not in {"web", "app", "email", "phone"}:
        raise ValueError("channel must be web, app, email or phone")
    return message.strip(), channel


def requested_fault(event):
    """Demo only: simulate a failure, if this deployment allows it."""
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    fault = headers.get("x-simulate-fault")
    if not fault:
        return None
    if os.environ.get("ALLOW_FAULT_SIMULATION") != "true":
        raise ValueError("fault simulation is turned off")
    if fault not in FAULTS:
        raise ValueError(f"unknown fault; use one of {sorted(FAULTS)}")
    return fault


def table():
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb", config=client_config(1, 2)).Table(os.environ["TABLE_NAME"])
    return _table


def create(event, context):
    global _services
    try:
        message, channel = parse_request(event)
        fault = requested_fault(event)
    except ValueError as error:
        return respond(400, {"error": str(error)})
    if _services is None:
        _services = Services()
    result = triage(message, channel, fault, _services, context.get_remaining_time_in_millis)
    if fault:
        result["simulatedFault"] = fault
    item = json.loads(json.dumps(result), parse_float=Decimal)
    item["expiresAt"] = int(time.time()) + RETENTION_SECONDS
    try:
        table().put_item(Item=item)
    except (ClientError, BotoCoreError) as error:
        log("save_failed", requestId=result["requestId"], reason=type(error).__name__)
        return respond(503, {"error": "The request was not saved. Please send it again."})
    log("triaged", requestId=result["requestId"], queue=result["queue"], note=result["aiNote"]["status"],
        reviewReasons=result["reviewReasons"], removed=result["privacy"]["removedByCode"])
    return respond(200, result)


def read(event):
    request_id = (event.get("pathParameters") or {}).get("requestId", "")
    try:
        item = table().get_item(Key={"requestId": request_id}).get("Item")
    except (ClientError, BotoCoreError):
        return respond(503, {"error": "Storage is not available. Please try again."})
    return respond(200, item) if item else respond(404, {"error": "request not found"})


def lambda_handler(event, context):
    return read(event) if event.get("httpMethod") == "GET" else create(event, context)
