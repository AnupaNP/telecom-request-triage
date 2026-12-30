#!/usr/bin/env bash
# Build the containers, upload the data, and start the SageMaker pipeline.
# Adapted from the workshop's scripts/deploy.sh.
# Usage: bash scripts/01_run_pipeline.sh RELEASE_VERSION     (for example v1)
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:-}"
if [[ "$#" != 1 || ! "$version" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$ ]]; then
  echo "Usage: bash scripts/01_run_pipeline.sh RELEASE_VERSION" >&2
  exit 2
fi
source scripts/common.sh
: "${TRAINING_INSTANCE_TYPE:?}" "${EVALUATION_INSTANCE_TYPE:?}" "${ENDPOINT_INSTANCE_TYPE:?}"
[[ -f data/requests.csv ]] || { echo "Run python3 scripts/prepare_data.py first." >&2; exit 2; }
docker info >/dev/null

echo "1/5 Creating storage (S3), image repository (ECR) and the job role"
aws cloudformation deploy --template-file infra/assets.yaml --stack-name "$PROJECT_STACK-assets" \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset
bucket=$(stack_output "$PROJECT_STACK-assets" ArtifactBucket)
repository_uri=$(stack_output "$PROJECT_STACK-assets" ImageRepositoryUri)
job_role=$(stack_output "$PROJECT_STACK-assets" TrainingRoleArn)
repository_name="${repository_uri#*/}"

echo "2/5 Building and uploading the training and serving containers"
aws ecr get-login-password | docker login --username AWS --password-stdin "${repository_uri%%/*}" >&2
publish_image() {
  local target="$1" tag="$2" details digest media_type
  if docker buildx version >/dev/null 2>&1; then
    docker buildx build --platform linux/amd64 --provenance=false --sbom=false -f ml/Dockerfile \
      --target "$target" --tag "$repository_uri:$tag" \
      --output type=registry,oci-mediatypes=false . >&2 || return
  else
    docker build -f ml/Dockerfile --target "$target" --tag "$repository_uri:$tag" . >&2 || return
    docker push "$repository_uri:$tag" >&2 || return
  fi
  details=$(aws ecr describe-images --repository-name "$repository_name" --image-ids "imageTag=$tag" \
    --query 'imageDetails[0].[imageDigest,imageManifestMediaType]' --output text) || return
  IFS=$'\t' read -r digest media_type <<< "$details"
  # SageMaker needs a single-platform Docker v2 image.
  if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ||
        "$media_type" != application/vnd.docker.distribution.manifest.v2+json ]]; then
    echo "Unexpected image format for $tag ($media_type)." >&2
    return 1
  fi
  # A digest names one exact image. A tag could be moved to a different one.
  printf '%s@%s\n' "$repository_uri" "$digest"
}
training_image=$(publish_image training "train-$version")
serving_image=$(publish_image serving "serve-$version")

echo "3/5 Uploading the dataset"
sha256() { python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"; }
data_uri="s3://$bucket/training-data/$(sha256 data/requests.csv)/requests.csv"
aws s3 cp --only-show-errors data/requests.csv "$data_uri"

echo "4/5 Creating the model registry and the pipeline"
definition=$(mktemp)
trap 'rm -f -- "$definition"' EXIT
python3 pipeline/definition.py --bucket "$bucket" --dataset-uri "$data_uri" \
  --training-image "$training_image" --serving-image "$serving_image" --job-role "$job_role" \
  --package-group "$PROJECT_STACK-registry" --version "$version" \
  --training-type "$TRAINING_INSTANCE_TYPE" --evaluation-type "$EVALUATION_INSTANCE_TYPE" \
  --serving-type "$ENDPOINT_INSTANCE_TYPE" > "$definition"
definition_key="pipelines/$version/$(sha256 "$definition").json"
aws s3 cp --only-show-errors "$definition" "s3://$bucket/$definition_key"
aws cloudformation deploy --template-file infra/registry.yaml --stack-name "$PROJECT_STACK-registry" \
  --no-fail-on-empty-changeset
aws cloudformation deploy --template-file infra/pipeline.yaml --stack-name "$PROJECT_STACK-pipeline" \
  --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --parameter-overrides \
  "ArtifactBucket=$bucket" "DefinitionKey=$definition_key" "JobRoleArn=$job_role" \
  "PackageGroup=$PROJECT_STACK-registry" "ImageRepositoryName=$repository_name"

echo "5/5 Starting the pipeline"
execution=$(aws sagemaker start-pipeline-execution --pipeline-name "$PROJECT_STACK-pipeline" \
  --pipeline-execution-description "Release candidate $version" --query PipelineExecutionArn --output text)
printf '\nPipeline run started:\n%s\n\nNext:\npython3 scripts/02_review_and_approve.py %s\n' "$execution" "$execution"
