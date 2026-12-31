# Evidence

Screenshots are from the live AWS run on 31 December 2026. The AWS account ID is hidden.

| Rubric item (marks) | Evidence | File |
|---|---|---|
| Automated cloud ML pipeline (10) | Pipeline graph or step list, all steps succeeded | `01-pipeline.png` |
| Gate and failure test (10) | Output of `pytest -v -s tests/test_release_gate.py` showing the rejection | `02-gate-failure-test.png` |
| | Dataset record from `data/requests.meta.json` | `02-dataset.json` |
| Registry, versioning, approval (10) | Model version with metrics, *Approved* status and reason | `03-registry.png` |
| Separate CI/CD deployment (10) | GitHub Actions run of *Deploy approved model* | `04-deploy-run.png`, [workflow runs](https://github.com/AnupaNP/telecom-request-triage/actions/workflows/deploy-model.yml) |
| Authenticated inference (7) | Output of `04_verify_inference.py`: signed 200, unsigned 403, model version | `05-inference.png` |
| Rollback (3) | [Decision note, section 5](../TECHNICAL_DECISIONS.md#5-rollback) | |
| FM integration (10) | `06_call_api.py normal` | `06-fm-normal.png` |
| Output validation (8) | `06_call_api.py normal --simulate fm_invalid_output` | `07-invalid-output.png` |
| PII handling (8) | `06_call_api.py pii`, showing `textSentToFoundationModel` | `08-pii.png` |
| Output safety (8) | `06_call_api.py normal --simulate fm_unsafe_output` and `06_call_api.py prompt_attack` | `09-unsafe.png`, `09-prompt-attack.png` |
| Failure handling (6) | `06_call_api.py normal --simulate fm_timeout` | `10-fm-timeout.png` |
| Cost clean-up | Output of `99_cleanup.sh all` | `11-cleanup.png` |

Demo video (4 min 15 s, captions, no sound): [docs/demo.mp4](../demo.mp4)
