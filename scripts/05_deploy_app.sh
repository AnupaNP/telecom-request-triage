#!/usr/bin/env bash
# Deploy the triage API (API Gateway + Lambda + guardrail + DynamoDB).
# Usage: bash scripts/05_deploy_app.sh          normal
#        bash scripts/05_deploy_app.sh --demo   also allows simulated failures for the demo
set -euo pipefail
cd "$(dirname "$0")/.."
faults=false
case "${1:-}" in
  "") ;;
  --demo) faults=true ;;
  *) echo "Usage: bash scripts/05_deploy_app.sh [--demo]" >&2; exit 2 ;;
esac
source scripts/common.sh

status=$(aws sagemaker describe-endpoint --endpoint-name "$PROJECT_STACK" --query EndpointStatus --output text 2>/dev/null || echo missing)
[[ "$status" == InService ]] || echo "Note: the ML endpoint is '$status'. The API will send every request to manual review until it is InService."

# The code only needs boto3, which Lambda already includes, so there is no build step.
sam deploy --template-file app/template.yaml --stack-name "$PROJECT_STACK-app" \
  --region "$AWS_REGION" --resolve-s3 --capabilities CAPABILITY_IAM \
  --no-confirm-changeset --no-fail-on-empty-changeset \
  --parameter-overrides "EndpointName=$PROJECT_STACK" "BedrockModelId=$BEDROCK_MODEL_ID" \
  "BedrockFoundationModel=${BEDROCK_MODEL_ID#*.}" \
  "AllowFaultSimulation=$faults"
echo "API: $(stack_output "$PROJECT_STACK-app" ApiUrl)"
echo "Fault simulation: $faults"
