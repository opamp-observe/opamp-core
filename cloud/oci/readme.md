<!--
Copyright 2026 opamp.info
Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at
http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
-->

# OCI Always Free GitHub runner

This Terraform configuration creates one Ubuntu ARM64 `VM.Standard.A1.Flex`
runner VM, a VCN, subnet, route, internet gateway, and SSH-only ingress rule.
The VM uses 2 OCPUs, 12 GB RAM, and a 100 GB boot volume by default. Create it
in the tenancy **home region** and check existing use of the Always Free
compute and 200 GB combined block-volume allowance first. Oracle can report
out-of-host-capacity even within the allowance; choose another availability
domain or retry later. The VM and networking have outbound internet access.

The VM installs Docker and amd64 container emulation. The existing container
regression pack includes x86_64 artifacts, so the runner sets
`DOCKER_DEFAULT_PLATFORM=linux/amd64`. Emulation can be slow and individual
upstream images or binaries may fail on ARM. The workflow records each scenario
result; passing the complete AWS pack on this smaller ARM host is not yet
established. It does not deploy the AWS two-instance environment.

## Provision

Install Terraform and configure the OCI provider using the normal OCI CLI
configuration or `OCI_*` environment variables. Use a pinned Ubuntu ARM64
image OCID for the home region. Supply a public key and restrict SSH to your
operator IP. For example:

```bash
cd cloud/oci
terraform init
terraform apply \
  -var='tenancy_ocid=ocid1.tenancy...' \
  -var='compartment_ocid=ocid1.compartment...' \
  -var='ubuntu_arm_image_ocid=ocid1.image...' \
  -var="ssh_public_key=$(cat ~/.ssh/id_ed25519.pub)" \
  -var='ssh_source_cidr=203.0.113.10/32'
terraform output -raw runner_public_ip
```

Treat Terraform state as private. Registration tokens and GitHub credentials
are never Terraform inputs or instance metadata. If the instance is replaced,
remove its offline registration from the repository's **Settings → Actions →
Runners** page.

## Enroll

Find the current Linux ARM64 actions runner release version and SHA256 in
[GitHub's runner setup instructions](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners).
Use a `gh` login with permission to administer repository runners. From the
repository root:

```bash
bash cloud/oci/enroll_runner.sh \
  opamp-observe/opamp-core \
  "$(terraform -chdir=cloud/oci output -raw runner_public_ip)" \
  ~/.ssh/id_ed25519 \
  RUNNER_VERSION \
  RUNNER_ARCHIVE_SHA256
```

The script fetches a short-lived registration token on the operator machine,
passes it over SSH, verifies the downloaded runner archive, and starts its
systemd service. The runner has the `opamp-oci` label. Enroll only in a
repository whose workflows and contributors you trust: jobs execute code on
the VM and the runner user belongs to the Docker group.

## Run the regression pack

Set the repository variable `CLOUD_PROVIDER=oci`, or dispatch **Build and
optionally deploy Fluent OpAMP** with `cloud_provider=oci`. The build remains
on a hosted runner. The OCI job runs every scenario from
`tests/test-containers/run_regression_pack.py` and continues after failures so
the full result matrix appears in the job summary. `OCI_REGRESSION_ONLY` and
`OCI_REGRESSION_SKIP` accept space-separated scenario IDs for focused runs.
Leave both unset for the complete pack. The detailed report and scenario
evidence are copied to an archive under `/opt/opamp-runner/results/` on the VM;
GitHub retains the Markdown report and archive path in the step summary.
Retrieve archives over SSH before destroying the VM. Monitor disk usage and
remove old archives when no longer needed.

The 360-minute job limit may be reached during amd64 emulation. An OCI account
must have available A1 capacity and enough free block storage. To stop using
the runner, first remove its registration in GitHub, then run
`terraform destroy` from `cloud/oci` with the same variables.

Sources: [OCI Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm),
[GitHub self-hosted runner requirements](https://docs.github.com/en/actions/reference/runners/self-hosted-runners).
