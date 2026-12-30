# Demo script (aim for 4 minutes 30 seconds)

Before recording: endpoint *InService*, app deployed with `--demo`, CloudShell font large, account ID hidden, browser tabs open. Run each command once to warm up.

| Time | Show | Say |
|---|---|---|
| 0:00 | Architecture diagram | "This routes telecom customer requests. My ML model picks the team. A foundation model writes a note for the agent." |
| 0:30 | Pipeline run, then the approved version in the registry | "The pipeline trains, evaluates and applies four release criteria. I approved version v1, with a reason." |
| 1:00 | GitHub Actions deployment run | "A separate workflow deployed that approved version, with no stored AWS keys." |
| 1:20 | `python3 scripts/04_verify_inference.py` | "A signed call works and shows version v1. The same call without a signature is refused." |
| 2:00 | `python3 scripts/06_call_api.py normal` | "The ML model chose the team. The foundation model wrote the note, and it passed validation." |
| 2:40 | `python3 scripts/06_call_api.py pii` | "All these details are invented. This field shows exactly what the foundation model received: the personal data is gone." |
| 3:20 | `python3 scripts/06_call_api.py normal --simulate fm_timeout` | "Now I simulate the foundation model being down. The request still reaches the right team and is marked for review." |
| 3:50 | `python3 scripts/06_call_api.py normal --simulate fm_unsafe_output` | "Here I inject an unsafe answer. The real guardrail blocks it, so the agent never sees it." |
| 4:20 | Evidence folder | "The remaining evidence is linked in the repository." |

Say clearly that the last two are simulated faults.
