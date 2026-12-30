#!/usr/bin/env bash
# Deploy one APPROVED model package to the endpoint, then prove the right version is live.
# GitHub Actions runs this. Adapted from the workshop's scripts/deploy-approved.sh.
# Rollback uses the same script with the ARN of an earlier approved version.
set -euo pipefail
cd "$(dirname "$0")/.."

package_arn="${1:-}"
if [[ "$#" != 1 ]]; then
  echo "Usage: bash scripts/deploy_approved.sh MODEL_PACKAGE_ARN" >&2
  exit 2
fi
source scripts/common.sh
: "${MODEL_EXECUTION_ROLE_ARN:?Set MODEL_EXECUTION_ROLE_ARN (output ModelExecutionRoleArn of the GitHub IAM stack)}"

group="$PROJECT_STACK-registry"
number="${package_arn##*/}"
if [[ ! "$number" =~ ^[1-9][0-9]*$ ||
      "$package_arn" != arn:*:sagemaker:"$AWS_REGION":"$ACCOUNT_ID":model-package/"$group/$number" ]]; then
  echo "Use a versioned package ARN from the $group group in this account and region." >&2
  exit 2
fi

release=$(aws sagemaker describe-model-package --model-package-name "$package_arn" \
  --query '[ModelApprovalStatus,ModelPackageStatus,InferenceSpecification.Containers[0].Image,InferenceSpecification.Containers[0].ModelDataUrl,CustomerMetadataProperties.ReleaseVersion,InferenceSpecification.SupportedRealtimeInferenceInstanceTypes[0]]' \
  --output text)
IFS=$'\t' read -r approval status image_uri model_uri version instance_type <<< "$release"

# The gate: nothing unapproved goes past this line.
if [[ "$approval" != Approved || "$status" != Completed ]]; then
  echo "Deployment blocked: the package must be Approved and Completed (found $approval, $status)." >&2
  exit 3
fi

bucket=$(stack_output "$PROJECT_STACK-assets" ArtifactBucket)
repository_uri=$(stack_output "$PROJECT_STACK-assets" ImageRepositoryUri)
if [[ ! "$image_uri" =~ @sha256:[0-9a-f]{64}$ || "$image_uri" != "$repository_uri@"* ||
      "$model_uri" != "s3://$bucket/training-output/"*/model.tar.gz ]]; then
  echo "The package does not point to this project's own image and model files." >&2
  exit 2
fi

previous=$(stack_output "$PROJECT_STACK" ReleaseVersion 2>/dev/null || echo none)
printf 'Live version before: %s\nDeploying version:   %s\nPackage:             %s\n' "$previous" "$version" "$package_arn"

aws cloudformation deploy --template-file infra/endpoint.yaml --stack-name "$PROJECT_STACK" \
  --no-fail-on-empty-changeset --parameter-overrides \
  "ArtifactBucket=$bucket" "ArtifactKey=${model_uri#"s3://$bucket/"}" "ImageUri=$image_uri" \
  "InstanceType=$instance_type" "ModelExecutionRoleArn=$MODEL_EXECUTION_ROLE_ARN" \
  "ReleaseVersion=$version" "ModelPackageArn=$package_arn"

aws sagemaker describe-endpoint --endpoint-name "$PROJECT_STACK" \
  --query '{Endpoint:EndpointName,Status:EndpointStatus,Config:EndpointConfigName}' --output table

# Smoke test: ask the live endpoint which version it is running.
result=$(mktemp)
trap 'rm -f -- "$result"' EXIT
aws sagemaker-runtime invoke-endpoint --endpoint-name "$PROJECT_STACK" \
  --content-type application/json --body '{"message":"my bill has a charge i do not recognise"}' \
  --cli-binary-format raw-in-base64-out "$result" >/dev/null
python3 - "$result" "$version" <<'PY'
import json
import sys

answer = json.load(open(sys.argv[1], encoding="utf-8"))
print("Live answer:", json.dumps(answer))
if answer.get("modelVersion") != sys.argv[2]:
    sys.exit(f"Verification FAILED: expected {sys.argv[2]}, endpoint reports {answer.get('modelVersion')}")
print(f"Verified: the endpoint is running {sys.argv[2]}")
PY
