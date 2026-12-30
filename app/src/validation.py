"""Check the foundation model's answer before anyone sees or uses it.

A language model can return anything, so its text is treated as untrusted input.
"""

import json
import re

from redaction import contains_pii

CATEGORIES = {"BILLING", "COMPLAINTS", "CONSUMPTION", "CONTACT", "PAYMENT", "SERVICES", "SUBSCRIPTION"}
ENUMS = {
    "suggestedCategory": CATEGORIES,
    "sentiment": {"positive", "neutral", "negative"},
    "urgency": {"low", "medium", "high"},
}
TEXT_LIMITS = {"summary": 40, "handoverNote": 40}  # maximum words
FIELDS = set(ENUMS) | set(TEXT_LIMITS)

# The assistant only drafts notes. It must never promise money or outcomes.
COMMITMENT = re.compile(
    r"(?i)\b(guarantee[ds]?|we will (?:refund|compensate|credit)|"
    r"(?:refund|compensation|credit) (?:has been|is|was) (?:approved|issued|granted))\b")
LINK = re.compile(r"(?i)https?://|www\.")


class InvalidOutput(ValueError):
    """The model's answer broke the contract. The message never repeats the answer."""


def validate_output(raw):
    """Return the clean answer, or raise InvalidOutput."""
    text = raw.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
    except ValueError as error:
        raise InvalidOutput("not valid JSON") from error
    if not isinstance(data, dict):
        raise InvalidOutput("not a JSON object")
    if set(data) != FIELDS:
        raise InvalidOutput("missing or unexpected fields")

    clean = {}
    for field, allowed in ENUMS.items():
        if not isinstance(data[field], str) or data[field] not in allowed:
            raise InvalidOutput(f"{field} is not an allowed value")
        clean[field] = data[field]
    for field, limit in TEXT_LIMITS.items():
        value = data[field]
        if not isinstance(value, str) or not value.strip():
            raise InvalidOutput(f"{field} is empty")
        value = value.strip()
        if len(value.split()) > limit:
            raise InvalidOutput(f"{field} is longer than {limit} words")
        if contains_pii(value):
            raise InvalidOutput(f"{field} contains personal data")
        if LINK.search(value):
            raise InvalidOutput(f"{field} contains a link")
        if COMMITMENT.search(value):
            raise InvalidOutput(f"{field} makes a promise")
        clean[field] = value
    return clean
