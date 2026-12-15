#!/usr/bin/env bash
# Copyright 2026 opamp.info
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
MMDC_BIN="${REPO_ROOT}/tools/mermaid/node_modules/.bin/mmdc"
PUPPETEER_CONFIG="${REPO_ROOT}/tools/mermaid/puppeteer-config.json"
PUPPETEER_CACHE_DIR="${REPO_ROOT}/tools/mermaid/.cache/puppeteer"
MERMAID_RUNTIME_LIB="${REPO_ROOT}/tools/mermaid-runtime/usr/lib/x86_64-linux-gnu:${REPO_ROOT}/tools/mermaid-runtime/lib/x86_64-linux-gnu"

if ! command -v node >/dev/null 2>&1; then
  echo "Node.js was not found on PATH. Install Node.js to render Mermaid diagrams." >&2
  exit 1
fi

if [[ ! -x "${MMDC_BIN}" ]]; then
  echo "Missing Mermaid CLI at ${MMDC_BIN}. Install tooling first." >&2
  exit 1
fi

if [[ ! -f "${PUPPETEER_CONFIG}" ]]; then
  echo "Missing Puppeteer config at ${PUPPETEER_CONFIG}." >&2
  exit 1
fi

export PUPPETEER_CACHE_DIR
export LD_LIBRARY_PATH="${MERMAID_RUNTIME_LIB}${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}"
export TMPDIR=/tmp
export TMP=/tmp
export TEMP=/tmp

exec "${MMDC_BIN}" -p "${PUPPETEER_CONFIG}" "$@"
