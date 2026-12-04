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

# Enroll the VM after Terraform provisioning without putting a token in state.
# Parameters: repository slug, public IP, SSH private key, runner version, SHA256.
repository_slug="${1:?repository owner/name is required}"
runner_ip="${2:?runner public IP is required}"
ssh_private_key="${3:?SSH private key path is required}"
runner_version="${4:?runner version is required}"
runner_sha256="${5:?runner archive SHA256 is required}"
runner_name="${RUNNER_NAME:-opamp-oci}"
script_directory="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ ! "$repository_slug" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; then
  echo "Repository must be owner/name." >&2
  exit 1
fi
if [[ ! "$runner_ip" =~ ^[0-9.]+$ ]]; then
  echo "Use the IPv4 address from terraform output." >&2
  exit 1
fi
if [[ ! "$runner_name" =~ ^[A-Za-z0-9_.-]+$ ]]; then
  echo "Runner name contains unsupported characters." >&2
  exit 1
fi
if [[ ! "$runner_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || [[ ! "$runner_sha256" =~ ^[0-9a-fA-F]{64}$ ]]; then
  echo "Supply a version and its 64-character SHA256 digest." >&2
  exit 1
fi

gh auth status >/dev/null
registration_token="$(gh api --method POST "repos/${repository_slug}/actions/runners/registration-token" --jq .token)"
[[ -n "$registration_token" ]] || { echo "GitHub did not return a registration token." >&2; exit 1; }

ssh -i "$ssh_private_key" -o StrictHostKeyChecking=accept-new "ubuntu@${runner_ip}" \
  'cloud-init status --wait && test -f /var/lib/opamp-oci-ready'
scp -i "$ssh_private_key" -o StrictHostKeyChecking=accept-new \
  "${script_directory}/register_runner.sh" "ubuntu@${runner_ip}:/tmp/opamp-register-runner.sh"
ssh -i "$ssh_private_key" "ubuntu@${runner_ip}" \
  "sudo install -o runner -g runner -m 700 /tmp/opamp-register-runner.sh /opt/opamp-runner/register_runner.sh && sudo -u runner /opt/opamp-runner/register_runner.sh '$repository_slug' '$runner_name' '$runner_version' '$runner_sha256'" \
  <<< "$registration_token"
unset registration_token
ssh -i "$ssh_private_key" "ubuntu@${runner_ip}" \
  'cd /opt/opamp-runner && sudo ./svc.sh install runner && sudo ./svc.sh start'
echo "Runner ${runner_name} registered for ${repository_slug}."
