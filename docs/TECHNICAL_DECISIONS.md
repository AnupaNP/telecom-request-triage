# Technical Decision Note: Telecom Request Triage

An ML model routes each customer request to one of seven teams. A foundation model (FM) drafts a note for the agent. See the [diagram](architecture.png).

## 1. Architecture and implementation

- **TF-IDF and logistic regression on SageMaker:** cheap, fast and explainable. One pipeline trains, evaluates, gates and registers every candidate. Training runs as a processing job, because this new AWS account has no quota for CPU training jobs.
- **Separate GitHub Actions deployment with OIDC:** its own permissions, and no stored AWS keys.
- **One Lambda behind an IAM-protected API:** unsigned calls get HTTP 403.
- **The FM never decides the route:** an FM fault cannot misroute a request.

## 2. Registration and release criteria

All four must hold on held-back data, with duplicates removed before the split:

- **Macro-F1 ≥ 0.95:** all teams count equally. The first model scored 0.997, so a lower score signals a fault.
- **Lowest team recall ≥ 0.90:** no team is neglected.
- **Complaints recall ≥ 0.95:** a misrouted complaint costs most.
- **At least 100 test rows per team:** one error moves recall by one point at most.

A local test trains a model on shuffled labels, and the same gate rejects it. Passing models wait as *PendingManualApproval*. A reviewer approves with a reason, and deployment refuses anything else. Released version `[v1]`: macro-F1 `[ ]`, lowest recall `[ ]`, complaints recall `[ ]`.

## 3. Foundation model safety controls

- **Personal data:** our code removes phone, NIC, card, account, email and stated names. A Bedrock guardrail masks remaining names and addresses. Only then does the FM see the text. Logs hold no message text.
- **Output validation:** exact JSON fields, allowed values and word limits, with no personal data, links or promises.
- **Unsafe content:** the guardrail blocks attacks before the FM, and harmful or personal output before the agent.

## 4. Failure handling

| Failure | Result |
|---|---|
| FM slow or down, or invalid output | One retry, then a fixed message and human review. ML routing continues. |
| Guardrail down | The FM is not called. Same fallback. |
| ML endpoint down, or score below 0.50 | Manual review queue |
| Storage down | HTTP 503, so the caller resends |

## 5. Rollback

**Perform:** run the same deployment workflow with the ARN of the last good approved version, then mark the bad version *Rejected*. The original model file and image are reused, so nothing is retrained. **Verify:** the workflow fails unless the live endpoint reports the requested `modelVersion`. Then confirm it is *InService*, repeat the signed test call, and watch 5XX errors and latency for 15 minutes.
