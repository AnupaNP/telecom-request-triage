"""Layer 1 of PII protection: remove structured personal data inside our own code.

This runs before any other service sees the text. Patterns catch data with a
fixed shape (phone, NIC, card, email). Free-form data such as names in unusual
positions and street addresses is caught by layer 2, the Bedrock guardrail.
"""

import re


def _luhn_valid(digits):
    """The checksum used by real payment card numbers."""
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def _card(match):
    digits = re.sub(r"\D", "", match.group())
    return "[CARD]" if 13 <= len(digits) <= 19 and _luhn_valid(digits) else match.group()


_NAME = r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)"

# Order matters: longer and more specific patterns come first.
RULES = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
    ("CARD", re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)"), _card),
    # Sri Lankan NIC: 9 digits + V/X (old) or 12 digits starting 19/20 (new)
    ("NIC", re.compile(r"(?<!\d)(?:\d{9}\s?[VvXx]\b|(?:19|20)\d{10}(?!\d))"), "[NIC]"),
    # +94 77 123 4567, 0771234567, 011-234-5678
    ("PHONE", re.compile(r"(?<!\d)(?:\+?94[\s-]?|0)\d{2}[\s-]?\d{3}[\s-]?\d{4}(?!\d)"), "[PHONE]"),
    ("ACCOUNT", re.compile(r"(?i)\b(account|acc|a/c|customer id)(\s*(?:no|number|#)?\.?\s*(?:is|:)?\s*)[A-Z]{0,3}\d{5,}"), r"\1\2[ACCOUNT]"),
    ("LONG_NUMBER", re.compile(r"(?<!\d)\d{9,}(?!\d)"), "[NUMBER]"),
    ("NAME", re.compile(r"((?i:\bmy name is|\bname\s*:)\s+)" + _NAME + r"{0,3}"), r"\1[NAME]"),
    ("NAME", re.compile(r"((?i:\bi am|\bi'm|\bthis is)\s+)" + _NAME + r"{1,3}"), r"\1[NAME]"),
]


def redact(text):
    """Return (safe text, how many items of each type were removed)."""
    counts = {}
    for name, pattern, replacement in RULES:
        found = 0

        def substitute(match):
            nonlocal found
            new = replacement(match) if callable(replacement) else match.expand(replacement)
            found += new != match.group()
            return new

        text = pattern.sub(substitute, text)
        if found:
            counts[name] = counts.get(name, 0) + found
    return text, counts


def contains_pii(text):
    return bool(redact(text)[1])
