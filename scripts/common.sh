# Shared by the numbered shell scripts. Loads the settings written by 00_preflight.py.
export AWS_PAGER=""
if [[ -f config.env ]]; then
  # shellcheck disable=SC1091
  source config.env
fi
: "${AWS_REGION:?Run python3 scripts/00_preflight.py first}"
: "${ACCOUNT_ID:?Run python3 scripts/00_preflight.py first}"
: "${PROJECT_STACK:?Run python3 scripts/00_preflight.py first}"
export AWS_REGION ACCOUNT_ID PROJECT_STACK
export AWS_DEFAULT_REGION="$AWS_REGION"

# Stop early if we are pointed at the wrong AWS account.
caller=$(aws sts get-caller-identity --query Account --output text)
if [[ "$caller" != "$ACCOUNT_ID" ]]; then
  echo "This terminal is signed in to account $caller, but config.env says $ACCOUNT_ID." >&2
  exit 2
fi

stack_output() {  # stack_output STACK OUTPUT_KEY
  aws cloudformation describe-stacks --stack-name "$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue | [0]" --output text
}
