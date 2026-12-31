# Reused code and contributions

This project builds on two workshop repositories by Ravindu Nirmal Fernando (MIT licence):

- **W1**: [sagemaker-ai-signal-to-action-workshop](https://github.com/rav94/sagemaker-ai-signal-to-action-workshop)
- **W2**: [ai-signal-insight-action-workshop](https://github.com/rav94/ai-signal-insight-action-workshop)

| File | Origin |
|---|---|
| `ml/serve.py` | **Reused** from W1. Only the model file name changed. |
| `infra/assets.yaml`, `registry.yaml`, `pipeline.yaml`, `studio.yaml` | **Reused** from W1 with names changed |
| `ml/Dockerfile` | **Reused** from W1 with paths changed |
| `ml/dataset.py`, `train.py`, `evaluate.py` | **Adapted** from W1: new data and labels, new metrics and report |
| `pipeline/definition.py` | **Adapted** from W1: steps kept, gate replaced by four criteria from a file |
| `infra/github-iam.yaml`, `infra/endpoint.yaml` | **Adapted** from W1: rollback-drill alarm removed |
| `scripts/01_run_pipeline.sh`, `03_setup_github.sh`, `deploy_approved.sh`, `smoke_containers.sh` | **Adapted** from W1: simplified, version check and rollback use |
| `.github/workflows/*` | **Adapted** from W1: unit tests, reason input |
| `app/` | **New**, using ideas from W2: Converse API, JSON contract, guardrail resource, simulated failures. W2's event-driven flow is replaced by one Lambda. |
| `app/src/redaction.py`, time budgets, output guardrail step, IAM-protected API | **New** |
| `pipeline/gate_criteria.json`, `local_gate.py` | **New** |
| `scripts/prepare_data.py`, `make_synthetic_sample.py`, `00_`, `02_`, `04_`, `05_`, `06_`, `99_` | **New** |
| `tests/`, `docs/`, `data/sample_requests.csv`, `data/test_cases.json` | **New** |

Training data: Bitext Telco dataset (CDLA-Sharing-1.0), see [data/README.md](data/README.md).

## Use of AI assistance

The files marked new or adapted, and the documents, were drafted with Claude (Anthropic).

My own work: I chose the use case and the dataset, submitted the proposal, and agreed the release criteria. I set up the GitHub repository and the AWS account, trained and tested the model on my laptop, ran the pipeline on AWS, reviewed the scores and approved version v1 with a reason. I deployed the model and the app, ran the safety and failure tests, and recorded the demo. Claude edited my recording and added the captions.
