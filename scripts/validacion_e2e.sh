#!/usr/bin/env bash
set -uo pipefail

API_URL="${API_URL:-http://127.0.0.1:8080}"
OFFLINE=0
PYTHON="${PYTHON:-.venv/bin/python}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --offline) OFFLINE=1; shift ;;
    --api-url) API_URL="$2"; shift 2 ;;
    *) echo "Uso: $0 [--offline] [--api-url http://host:port]"; exit 2 ;;
  esac
done

PASS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0

run_check() {
  local name="$1"
  shift
  printf "[CHECK] %-45s " "$name"
  if "$@" >/tmp/egia_validate_step.log 2>&1; then
    echo "PASS"
    PASS_COUNT=$((PASS_COUNT + 1))
  else
    echo "FAIL"
    sed -n '1,20p' /tmp/egia_validate_step.log
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
}

skip_check() {
  local name="$1"
  local reason="$2"
  printf "[CHECK] %-45s SKIP (%s)\n" "$name" "$reason"
  SKIP_COUNT=$((SKIP_COUNT + 1))
}

run_check "Suite unitaria completa" "$PYTHON" -m unittest discover -s tests
run_check "Polars + validacion de calidad (dry-run)" "$PYTHON" -m pipeline.processing.polars_pipeline --dry-run

if "$PYTHON" -c "import evaluation.bias_gender" >/dev/null 2>&1; then
  run_check "Representatividad de fuentes (bias_gender)" "$PYTHON" -m evaluation.bias_gender
else
  skip_check "Representatividad de fuentes (bias_gender)" "módulo no fusionado aún en esta rama"
fi

if [[ "$OFFLINE" -eq 1 ]]; then
  skip_check "API /api/v1/health" "--offline"
  skip_check "API /api/v1/privacy" "--offline"
  skip_check "Chatbot consulta factual + explicabilidad" "--offline"
  skip_check "Chatbot abstencion sin respuesta" "--offline"
else
  run_check "API /api/v1/health" curl -fsS "${API_URL}/api/v1/health"
  run_check "API /api/v1/privacy (aviso IA + retencion)" curl -fsS "${API_URL}/api/v1/privacy"
  run_check "Chatbot consulta + trazabilidad" bash -c \
    "curl -fsS -X POST '${API_URL}/api/v1/query' -H 'Content-Type: application/json' -d '{\"question\":\"¿Qué ayudas al transporte se aprobaron?\",\"include_fact_check\":false,\"include_trace\":true}' | grep -q '\"ai_notice\"'"
  run_check "Chatbot abstencion ante pregunta imposible" bash -c \
    "curl -fsS -X POST '${API_URL}/api/v1/query' -H 'Content-Type: application/json' -d '{\"question\":\"¿Cuál fue el precio del bitcoin en Tokio en diciembre de 2030?\",\"include_fact_check\":false}' | grep -q '\"abstained\":true'"
fi

echo "------------------------------------------------------------"
echo "RESUMEN VALIDACION E2E: PASS=${PASS_COUNT} FAIL=${FAIL_COUNT} SKIP=${SKIP_COUNT}"
[[ "$FAIL_COUNT" -eq 0 ]]
