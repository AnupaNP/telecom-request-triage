# Telecom Request Triage

Routes telecom customer requests to the right team with a custom ML model, and drafts a safe note for the agent with a managed foundation model. Built on AWS for the Applied AI Deployment assessment, MSc in Data Science and AI, University of Moratuwa.

![Architecture](docs/architecture.png)

| Document | |
|---|---|
| [Proposal](docs/PROPOSAL.md) | Use case, users, data, failure scenario |
| [Technical decision note](docs/TECHNICAL_DECISIONS.md) | Design, release criteria, safety, failures, rollback |
| [Evidence](docs/evidence/README.md) | One item per marking criterion, and the demo video |
| [Reused code and contributions](CONTRIBUTIONS.md) | What came from the workshop, what is new |

## Folders

| Folder | Contents |
|---|---|
| `ml/` | Train, evaluate and serve the classifier; Dockerfile |
| `pipeline/` | SageMaker pipeline, release criteria, local version of the gate |
| `infra/` | CloudFormation templates for storage, registry, pipeline, endpoint and GitHub access |
| `app/` | Triage API: Lambda code, guardrail and permissions |
| `scripts/` | Numbered commands, run in order |
| `tests/` | Tests that need no AWS account |

## Test on your computer (no AWS, no cost)

Needs Python 3.13.

```bash
pip install -r requirements-dev.txt
python -m pytest -v -s tests/test_release_gate.py   # includes the model that must be rejected
python -m pytest -q                                 # everything
```

To measure the real model locally:

```bash
python scripts/prepare_data.py
python ml/train.py
python -c "import tarfile; t = tarfile.open('artifacts/model.tar.gz', 'w:gz'); [t.add('artifacts/model/' + n, n) for n in ('request_classifier.joblib', 'model-version.txt')]; t.close()"
python ml/evaluate.py --model artifacts/model.tar.gz --data data/requests.csv --report artifacts/evaluation.json
python pipeline/local_gate.py artifacts/evaluation.json
```

## Deploy to AWS

Use [AWS CloudShell](https://console.aws.amazon.com/cloudshell) in the region you will use, signed in with administrator access. The commands below use Mumbai (`ap-south-1`). It already has the AWS CLI, SAM CLI, Python and Docker. Push this repository to GitHub first, then in CloudShell:

```bash
git clone https://github.com/OWNER/telecom-request-triage.git
cd telecom-request-triage

python3 scripts/00_preflight.py --region ap-south-1 --test-model   # account, quotas, model access
python3 scripts/prepare_data.py                    # download and clean the dataset
bash    scripts/01_run_pipeline.sh v1              # train, evaluate, gate, register
python3 scripts/02_review_and_approve.py RUN_ARN   # read the report, then decide
bash    scripts/03_setup_github.sh OWNER/telecom-request-triage
```

Add the five printed variables in GitHub. Then **Actions > Deploy approved model > Run workflow** with the approved package ARN. When it is green:

```bash
python3 scripts/04_verify_inference.py             # signed works, unsigned refused
bash    scripts/05_deploy_app.sh --demo            # API with simulated failures allowed
python3 scripts/06_call_api.py normal
python3 scripts/06_call_api.py pii
python3 scripts/06_call_api.py normal --simulate fm_timeout
```

Leave out `--demo` for normal use. Simulated failures are then refused.

Optional, to see the pipeline graph in SageMaker Studio:

```bash
source config.env
bucket=$(aws cloudformation describe-stacks --stack-name $PROJECT_STACK-assets --query "Stacks[0].Outputs[?OutputKey=='ArtifactBucket'].OutputValue" --output text)
aws cloudformation deploy --template-file infra/studio.yaml --stack-name $PROJECT_STACK-studio --capabilities CAPABILITY_IAM --parameter-overrides ProjectStackName=$PROJECT_STACK ArtifactBucket=$bucket
```

## Clean up

The endpoint costs money every hour it exists, even when idle.

```bash
bash scripts/99_cleanup.sh endpoint   # stop the hourly charge, keep the rest
bash scripts/99_cleanup.sh all        # delete everything
```

SAM's own upload bucket (stack `aws-sam-cli-managed-default`) and the account's GitHub identity provider stay. Both are free or nearly free, and other projects may use them.

## If something goes wrong

| Message | What to do |
|---|---|
| `STOP ... no quota` | In the Service Quotas console, request 1 for the quota named in the message |
| Bedrock mentions *use case details* | Submit the Anthropic form in the Bedrock console (Model catalog), wait 15 minutes, run the preflight again |
| Bedrock access denied on a new account | Submit the Anthropic form in the Bedrock console, wait 15 minutes and try again. If it is still refused, pass another model with `--model-id` |
| `tag already exists` | Use a new version name, such as `v2`. Image tags cannot be overwritten. |
| `Deployment blocked` | The package is not approved. Run script 02 again. |
| Workflow cannot assume the role | Run script 03 again with the exact OWNER/REPO, and deploy from `main` |
| Stack is `ROLLBACK_COMPLETE` | Delete that stack in the CloudFormation console and run the step again |

## Licence

Code: [MIT](LICENSE). Training data: CDLA-Sharing-1.0, see [data/README.md](data/README.md).
