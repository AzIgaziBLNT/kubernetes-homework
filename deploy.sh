#!/usr/bin/env bash
set -euo pipefail

if ! command -v helm >/dev/null 2>&1; then
  echo "Helm is not installed."
  exit 1
fi

RELEASE_NAME="fndcvh"
NAMESPACE="fndcvh"
CHART_PATH="./helm/webapp"

helm upgrade --install "${RELEASE_NAME}" "${CHART_PATH}" \
  --namespace "${NAMESPACE}" \
  --create-namespace

helm status "${RELEASE_NAME}" -n "${NAMESPACE}"
