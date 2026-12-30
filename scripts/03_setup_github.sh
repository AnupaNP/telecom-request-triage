#!/usr/bin/env bash
# Let ONE GitHub repository's main branch deploy, with no stored AWS keys (OIDC).
# Adapted from the workshop's scripts/setup-github-iam.sh.
# Usage: bash scripts/03_setup_github.sh OWNER/REPO
#    or: bash scripts/03_setup_github.sh 'repo:OWNER@ID/REPO@ID:ref:refs/heads/main'
set -euo pipefail
cd "$(dirname "$0")/.."
input="${1:-}"
pattern='^repo:([A-Za-z0-9-]+/[A-Za-z0-9_.-]+|[A-Za-z0-9-]+@[0-9]+/[A-Za-z0-9_.-]+@[0-9]+):ref:refs/heads/main$'
if [[ "$input" =~ $pattern ]]; then
  subject="$input"
elif [[ "$input" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$ ]]; then
  # Repositories created after 15 July 2026 identify themselves with numeric IDs as well as names.
  subject=$(python3 - "$input" <<'PY'
import json
import sys
import urllib.error
import urllib.request

try:
    with urllib.request.urlopen(f"https://api.github.com/repos/{sys.argv[1]}", timeout=20) as response:
        repo = json.load(response)
except urllib.error.HTTPError as error:
    sys.exit(f"GitHub returned {error.code}. The repository must be public for this lookup.")
print(f"repo:{repo['owner']['login']}@{repo['owner']['id']}/{repo['name']}@{repo['id']}:ref:refs/heads/main")
PY
  )
else
  echo "Usage: bash scripts/03_setup_github.sh OWNER/REPO" >&2
  exit 2
fi
source scripts/common.sh
echo "Only this GitHub identity will be trusted: $subject"

host=token.actions.githubusercontent.com
provider="arn:aws:iam::$ACCOUNT_ID:oidc-provider/$host"
if ! aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$provider" >/dev/null 2>&1; then
  aws iam create-open-id-connect-provider --url "https://$host" --client-id-list sts.amazonaws.com >/dev/null
  echo "Created the GitHub identity provider"
  sleep 10
fi

bucket=$(stack_output "$PROJECT_STACK-assets" ArtifactBucket)
repository_uri=$(stack_output "$PROJECT_STACK-assets" ImageRepositoryUri)
aws cloudformation deploy --template-file infra/github-iam.yaml --stack-name "$PROJECT_STACK-github-iam" \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --parameter-overrides \
  "GitHubOidcSubject=$subject" "ProjectStack=$PROJECT_STACK" "ArtifactBucket=$bucket" \
  "ImageRepositoryName=${repository_uri#*/}"

cat <<TXT

In GitHub: Settings > Secrets and variables > Actions > Variables tab.
Add these five repository VARIABLES (they are not secrets):

  AWS_REGION                $AWS_REGION
  AWS_ACCOUNT_ID            $ACCOUNT_ID
  PROJECT_STACK             $PROJECT_STACK
  AWS_DEPLOY_ROLE_ARN       $(stack_output "$PROJECT_STACK-github-iam" GitHubDeployRoleArn)
  MODEL_EXECUTION_ROLE_ARN  $(stack_output "$PROJECT_STACK-github-iam" ModelExecutionRoleArn)
TXT
