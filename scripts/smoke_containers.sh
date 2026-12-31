#!/usr/bin/env bash
# Build the real containers and run train -> evaluate -> gate -> serve without AWS.
# Adapted from the workshop's scripts/smoke-containers.sh.
# Usage: bash scripts/smoke_containers.sh [DATA_CSV]   (default: the made-up sample)
set -euo pipefail
cd "$(dirname "$0")/.."
data="${1:-data/sample_requests.csv}"
work=$(mktemp -d)
container=""
cleanup() {
  [[ -z "$container" ]] || docker rm -f "$container" >/dev/null 2>&1 || true
  rm -rf -- "$work" 2>/dev/null || true
}
trap cleanup EXIT
mkdir -p "$work/data" "$work/model" "$work/archive" "$work/evaluation"
cp "$data" "$work/data/requests.csv"

for target in training serving; do
  docker build -f ml/Dockerfile --target "$target" -t "triage:$target" .
done
user="$(id -u):$(id -g)"

echo "== Train"
docker run --rm --network none --user "$user" --entrypoint python -v "$work/data:/opt/ml/processing/data:ro" \
  -v "$work/archive:/opt/ml/processing/model" -e TRIAGE_MODEL_VERSION=smoke -e TRIAGE_MODEL_DIR=/tmp/model \
  -e TRIAGE_DATA_PATH=/opt/ml/processing/data/requests.csv \
  -e TRIAGE_MODEL_ARCHIVE=/opt/ml/processing/model/model.tar.gz triage:training /opt/program/train.py
tar -xzf "$work/archive/model.tar.gz" -C "$work/model"

echo "== Evaluate"
docker run --rm --network none --user "$user" --entrypoint python -v "$work/data:/data:ro" \
  -v "$work/archive:/model:ro" -v "$work/evaluation:/evaluation" triage:training /opt/program/evaluate.py \
  --model /model/model.tar.gz --data /data/requests.csv --report /evaluation/evaluation.json >/dev/null

echo "== Gate (the sample is small on purpose, so MinimumClassSupport rejects it)"
python3 pipeline/local_gate.py "$work/evaluation/evaluation.json" || true

echo "== Serve"
container=$(docker run -d -p 127.0.0.1::8080 -v "$work/model:/opt/ml/model:ro" triage:serving serve)
url="http://$(docker port "$container" 8080/tcp)"
for _ in {1..30}; do curl -fsS --max-time 2 "$url/ping" >/dev/null 2>&1 && break; sleep 1; done
answer=$(curl -fsS -H 'Content-Type: application/json' -d '{"message":"cancel my plan"}' "$url/invocations")
echo "$answer"
[[ "$answer" == *'"modelVersion": "smoke"'* ]]
code=$(curl -sS -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{"message":""}' "$url/invocations")
[[ "$code" == 400 ]]
echo "Container checks passed"
