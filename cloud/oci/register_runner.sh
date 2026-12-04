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

# Register one repository runner using a short-lived token supplied on stdin.
# Parameters: repository slug, runner name, runner version, runner archive SHA256.
repository_slug="${1:?repository owner/name is required}"
runner_name="${2:?runner name is required}"
runner_version="${3:?runner version is required}"
runner_sha256="${4:?runner SHA256 is required}"
runner_directory="/opt/opamp-runner"
runner_archive="${runner_directory}/actions-runner.tar.gz"
runner_url="https://github.com/actions/runner/releases/download/v${runner_version}/actions-runner-linux-arm64-${runner_version}.tar.gz"

if [[ ! "$repository_slug" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; then
  echo "Repository must be owner/name." >&2
  exit 1
fi
if [[ ! "$runner_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Runner version must use major.minor.patch." >&2
  exit 1
fi
if [[ ! "$runner_sha256" =~ ^[0-9a-fA-F]{64}$ ]]; then
  echo "Runner SHA256 must be a 64-character hexadecimal digest." >&2
  exit 1
fi
if [[ -e "${runner_directory}/.runner" ]]; then
  echo "This VM already has a registered runner." >&2
  exit 1
fi

IFS= read -r registration_token
[[ -n "$registration_token" ]] || { echo "Registration token is required on stdin." >&2; exit 1; }
cd "$runner_directory"
curl --fail --location --silent --show-error "$runner_url" --output "$runner_archive"
printf '%s  %s\n' "$runner_sha256" "$runner_archive" | sha256sum --check --status
tar --extract --gzip --file "$runner_archive"
rm "$runner_archive"
printf 'DOCKER_DEFAULT_PLATFORM=linux/amd64\n' > .env
chmod 600 .env
./config.sh --unattended \
  --url "https://github.com/${repository_slug}" \
  --token "$registration_token" \
  --name "$runner_name" \
  --labels opamp-oci \
  --work _work \
  --replace
unset registration_token
