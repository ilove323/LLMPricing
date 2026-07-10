#!/usr/bin/env bash

set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${LLM_PRICING_PROJECT_DIR:-$(cd -- "${SCRIPT_DIR}/.." && pwd)}"
CONFIG_PATH="${LLM_PRICING_CONFIG:-${PROJECT_DIR}/configs/pricing_sources.yaml}"
OUTPUT_DIR="${LLM_PRICING_OUTPUT_DIR:-${PROJECT_DIR}/output}"
CURRENT_EXCEL="${LLM_PRICING_CURRENT_EXCEL:-${OUTPUT_DIR}/llm_pricing.xlsx}"
CLI_PATH="${LLM_PRICING_CLI:-${PROJECT_DIR}/.venv/bin/llm-pricing}"
WORKERS="${LLM_PRICING_WORKERS:-10}"
LOCK_FILE="${LLM_PRICING_LOCK_FILE:-${OUTPUT_DIR}/.collect.lock}"

if [[ ! -x "${CLI_PATH}" ]]; then
    printf 'llm-pricing executable not found: %s\n' "${CLI_PATH}" >&2
    exit 1
fi
if ! command -v flock >/dev/null 2>&1; then
    printf 'flock is required for scheduled collection\n' >&2
    exit 1
fi
if [[ ! "${WORKERS}" =~ ^[1-9][0-9]*$ ]]; then
    printf 'LLM_PRICING_WORKERS must be a positive integer\n' >&2
    exit 1
fi

mkdir -p "${OUTPUT_DIR}"
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
    printf 'another pricing collection is already running\n' >&2
    exit 0
fi

TEMP_EXCEL="$(mktemp "${OUTPUT_DIR}/.llm_pricing.XXXXXX.xlsx")"
cleanup() {
    rm -f "${TEMP_EXCEL}"
}
trap cleanup EXIT

args=(
    collect
    --config "${CONFIG_PATH}"
    --output "${TEMP_EXCEL}"
    --workers "${WORKERS}"
)
if [[ -f "${CURRENT_EXCEL}" ]]; then
    args+=(--previous-excel "${CURRENT_EXCEL}")
fi

cd "${PROJECT_DIR}"
"${CLI_PATH}" "${args[@]}"
mv -f "${TEMP_EXCEL}" "${CURRENT_EXCEL}"
trap - EXIT

printf 'updated stable pricing snapshot: %s\n' "${CURRENT_EXCEL}"
