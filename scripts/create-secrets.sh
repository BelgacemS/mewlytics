#!/usr/bin/env bash
# Create the Secrets of the application in the local cluster, when they are missing.
#
#   scripts/create-secrets.sh
#
# Safe to run again: an existing Secret is kept as is. The cluster copy is the
# source of truth, since a new JWT key would invalidate every token issued.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROFILE="${MINIKUBE_PROFILE:-minikube}"
NAMESPACE=mewlytics
kube=(kubectl --context "$PROFILE")

# Keys are generated here and removed on exit, whatever happens
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

# Empty when the Secret is missing, an error when the cluster cannot be reached
secret_exists() {
  [[ -n "$("${kube[@]}" -n "$NAMESPACE" get secret "$1" --ignore-not-found -o name)" ]]
}

create_jwt_secret() {
  if secret_exists auth-jwt; then
    echo "secret auth-jwt exists, kept"
    return
  fi
  "$ROOT/scripts/gen-jwt-keys.sh" "$WORK_DIR/jwt" >/dev/null
  "${kube[@]}" -n "$NAMESPACE" create secret generic auth-jwt \
    --from-file=private.pem="$WORK_DIR/jwt/private.pem" \
    --from-file=public.pem="$WORK_DIR/jwt/public.pem"
}

# Only when missing: applying the file again would drop the labels that
# scripts/deploy.sh adds through Kustomize
ensure_namespace() {
  if [[ -z "$("${kube[@]}" get namespace "$NAMESPACE" --ignore-not-found -o name)" ]]; then
    "${kube[@]}" apply -f "$ROOT/k8s/base/namespace.yaml"
  fi
}

main() {
  ensure_namespace
  create_jwt_secret
}

main "$@"
