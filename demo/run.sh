#!/usr/bin/env bash
# Builds the agent, deploys it to a throwaway kind cluster and diagnoses three broken pods.
set -euo pipefail
cd "$(dirname "$0")/.."

CLUSTER=sre-agent-demo
kind get clusters | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER"
kubectl config use-context "kind-$CLUSTER"

docker build -t sre-agent:local .
kind load docker-image sre-agent:local --name "$CLUSTER"
kubectl apply -f deploy/rbac.yaml   # first: it creates the namespace
kubectl apply -f deploy/deployment.yaml
kubectl -n sre-agent rollout restart deployment/sre-agent
kubectl -n sre-agent rollout status deployment/sre-agent --timeout=120s
kubectl apply -f demo/broken-pods.yaml

kubectl -n sre-agent port-forward service/sre-agent 8000:8000 >/dev/null &
trap 'kill $!' EXIT

for pair in crashloop:CrashLoopBackOff bad-image:ImagePullBackOff oom:OOMKilled; do
  pod=${pair%%:*}
  expected=${pair##*:}
  found=""
  for _ in $(seq 60); do
    body=$(curl -s -X POST localhost:8000/analyze -H 'Content-Type: application/json' \
      -d "{\"namespace\":\"default\",\"pod_name\":\"$pod\"}" || true)
    if grep -q "\"issue\":\"$expected\"" <<<"$body"; then found=yes; break; fi
    sleep 3
  done
  echo "== $pod"
  echo "$body" | python3 -m json.tool
  if [ -z "$found" ]; then
    echo "Expected $expected for $pod. Pod state:" >&2
    kubectl describe pod "$pod" >&2
    kubectl get pod "$pod" -o jsonpath='{.status.containerStatuses}' >&2
    exit 1
  fi
done

echo "Done. Remove the cluster with: kind delete cluster --name $CLUSTER"
