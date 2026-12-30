#!/usr/bin/env bash
# Delete everything this project created in AWS. Capture your evidence first.
# Usage: bash scripts/99_cleanup.sh endpoint   delete only the endpoint (stops the hourly charge)
#        bash scripts/99_cleanup.sh all        delete everything
set -euo pipefail
cd "$(dirname "$0")/.."
mode="${1:-}"
[[ "$mode" == endpoint || "$mode" == all ]] || { echo "Usage: bash scripts/99_cleanup.sh endpoint|all" >&2; exit 2; }
source scripts/common.sh

echo "Account $ACCOUNT_ID, region $AWS_REGION, project $PROJECT_STACK"
echo "This permanently deletes: $([[ "$mode" == all ]] && echo "the API, stored requests, endpoint, pipeline, registered models, images and data" || echo "the endpoint")"
read -r -p "Type the project name ($PROJECT_STACK) to continue: " answer
[[ "$answer" == "$PROJECT_STACK" ]] || { echo "Cancelled."; exit 1; }

delete_stack() {
  aws cloudformation describe-stacks --stack-name "$1" >/dev/null 2>&1 || return 0
  echo "Deleting $1"
  aws cloudformation delete-stack --stack-name "$1"
  aws cloudformation wait stack-delete-complete --stack-name "$1"
}

if [[ "$mode" == endpoint ]]; then
  delete_stack "$PROJECT_STACK"
else
  bucket=$(stack_output "$PROJECT_STACK-assets" ArtifactBucket 2>/dev/null || echo None)
  delete_stack "$PROJECT_STACK-app"
  delete_stack "$PROJECT_STACK"
  delete_stack "$PROJECT_STACK-studio"
  delete_stack "$PROJECT_STACK-pipeline"
  for arn in $(aws sagemaker list-model-packages --model-package-group-name "$PROJECT_STACK-registry" \
      --query 'ModelPackageSummaryList[].ModelPackageArn' --output text 2>/dev/null || true); do
    aws sagemaker delete-model-package --model-package-name "$arn"
  done
  delete_stack "$PROJECT_STACK-registry"
  delete_stack "$PROJECT_STACK-github-iam"
  if [[ -n "$bucket" && "$bucket" != None ]]; then
    aws s3 rm "s3://$bucket" --recursive --only-show-errors
  fi
  delete_stack "$PROJECT_STACK-assets"
fi

echo "Endpoints still running in $AWS_REGION (should not list $PROJECT_STACK):"
aws sagemaker list-endpoints --query 'Endpoints[].[EndpointName,EndpointStatus]' --output text
