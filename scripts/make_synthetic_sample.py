"""Write data/sample_requests.csv: made-up requests for testing the plumbing.

These rows come from sentence templates, so any model scores very highly on
them. They exist so tests and CI run without downloading the real dataset.
Never quote metrics from this file as model results.
"""

import csv
import itertools
import random
from pathlib import Path

OPENERS = ["", "hi, ", "hello team, ", "please help, ", "can you help me, ", "good morning, ",
           "urgent: ", "i have a question, "]
CLOSERS = ["", " please", " thanks", " as soon as possible", " today", " asap", " when you can"]
CORES = {
    "BILLING": ["i want to dispute my invoice", "my bill has charges i do not recognise",
                "where can i see last month's invoice", "the amount on my bill is wrong",
                "send me a copy of my bill", "i was billed twice this month",
                "there is an unknown item on my invoice", "explain the charges on my bill"],
    "COMPLAINTS": ["the signal has been terrible for a week", "i want compensation for the outage",
                   "calls keep dropping at home", "i want to report a fault with my line",
                   "my internet has been down for three days", "nobody fixed the problem i reported",
                   "coverage in my village is very poor", "i need to report a network problem"],
    "CONSUMPTION": ["how much data have i used", "show my remaining minutes",
                    "set a data usage limit", "am i over my data allowance",
                    "check my excess data usage", "how many gigabytes are left",
                    "alert me at 80 percent of my data usage", "check usage for my number"],
    "CONTACT": ["let me talk to a human agent", "what is the customer service number",
                "i want to speak to a person", "what are your support opening hours",
                "connect me to an operator", "how do i reach customer support",
                "transfer me to a live agent", "is there someone i can speak to"],
    "PAYMENT": ["which payment methods do you accept", "i want to pay with my card",
                "set up automatic payments", "schedule a payment for friday",
                "can i pay using my mobile wallet", "make a payment now",
                "how do i pay online", "did my last payment go through"],
    "SERVICES": ["activate roaming for my trip", "turn on call forwarding",
                 "deactivate voicemail", "install fibre internet at my house",
                 "activate my new sim", "switch off call waiting",
                 "enable international roaming", "check if 5g works in my area"],
    "SUBSCRIPTION": ["cancel my plan", "upgrade me to a bigger plan",
                     "what is the cancellation fee", "i want to sign up for a family plan",
                     "move my number from another provider", "change to a cheaper plan",
                     "end my contract", "switch my subscription to prepaid"],
}
ROWS_PER_CLASS = 240


def build_rows():
    rng = random.Random(42)
    rows = []
    for label, cores in CORES.items():
        combos = [f"{o}{c}{e}" for o, c, e in itertools.product(OPENERS, cores, CLOSERS)]
        rows += [(text, label) for text in rng.sample(combos, ROWS_PER_CLASS)]
    rng.shuffle(rows)
    return rows


def write(path):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["text", "label"])
        writer.writerows(build_rows())


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "data" / "sample_requests.csv"
    write(target)
    print(f"Wrote {target}")
