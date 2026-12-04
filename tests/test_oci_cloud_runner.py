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

"""Contract checks for the OCI Always Free runner and full regression route."""

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
OCI_DIRECTORY = REPOSITORY_ROOT / "cloud" / "oci"
MAIN_WORKFLOW = REPOSITORY_ROOT / ".github" / "workflows" / "main_fluent-opamp.yml"


def test_terraform_stays_within_the_documented_a1_allocation() -> None:
    """Keep the default shape, memory, and boot volume inside Always Free bounds."""
    infrastructure = (OCI_DIRECTORY / "main.tf").read_text(encoding="utf-8")
    variables = (OCI_DIRECTORY / "variables.tf").read_text(encoding="utf-8")

    assert 'shape               = "VM.Standard.A1.Flex"' in infrastructure
    assert "ocpus         = 2" in infrastructure
    assert "memory_in_gbs = 12" in infrastructure
    assert "boot_volume_size_in_gbs = var.boot_volume_size_gb" in infrastructure
    assert "default     = 100" in variables
    assert "ssh_source_cidr" in variables
    assert "user_data           = base64encode(file(" in infrastructure
    assert "registration_token" not in infrastructure


def test_runner_enrollment_keeps_the_token_out_of_terraform() -> None:
    """Pass the temporary token through SSH stdin after infrastructure creation."""
    enrollment = (OCI_DIRECTORY / "enroll_runner.sh").read_text(encoding="utf-8")
    registration = (OCI_DIRECTORY / "register_runner.sh").read_text(encoding="utf-8")
    cloud_init = (OCI_DIRECTORY / "cloud_init.yaml").read_text(encoding="utf-8")

    assert "gh api --method POST" in enrollment
    assert '<<< "$registration_token"' in enrollment
    assert "IFS= read -r registration_token" in registration
    assert "sha256sum --check --status" in registration
    assert "--labels opamp-oci" in registration
    assert "DOCKER_DEFAULT_PLATFORM=linux/amd64" in registration
    assert "tonistiigi/binfmt" in cloud_init
    assert "docker-compose-plugin" in cloud_init
    assert "registration_token" not in cloud_init


def test_oci_mode_runs_the_full_aws_regression_pack_by_default() -> None:
    """Route OCI work to its runner and keep all scenarios enabled by default."""
    workflow = MAIN_WORKFLOW.read_text(encoding="utf-8")
    oci_job = workflow.split("  run_oci_regression:", maxsplit=1)[1].split(
        "  no_cloud_deployment:", maxsplit=1
    )[0]

    assert "runs-on: [self-hosted, Linux, ARM64, opamp-oci]" in oci_job
    assert "outputs.cloud_provider == 'oci'" in oci_job
    assert "regression_arguments=(--continue-on-failure)" in oci_job
    assert "docker compose version" in oci_job
    assert "OCI_REGRESSION_ONLY" in oci_job
    assert "OCI_REGRESSION_SKIP" in oci_job
    assert "python3 tests/test-containers/run_regression_pack.py" in oci_job
    assert "regression-pack-results.md" in oci_job
    assert "/opt/opamp-runner/results" in oci_job
