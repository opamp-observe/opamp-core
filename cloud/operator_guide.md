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

# Cloud deployment operator guide

This guide explains the AWS and Azure deployment automation for an operator who
understands infrastructure as code but is not expected to know either cloud's
product vocabulary. Provider-specific commands and parameters remain in the
[AWS guide](aws/readme.md) and [Azure guide](azure/README.md).

## Mental model

Both implementations create the same logical environment:

1. The workstation builds Python wheels and collects Linux bootstrap scripts.
2. A retained object store receives those deployment artifacts.
3. An infrastructure template creates networking, two Ubuntu VMs, and access
   controls.
4. Each VM downloads the artifacts and runs the shared installer.
5. The server starts the OpAMP services, Keycloak, OAuth2 Proxy, Nginx, and an
   OpenTelemetry Collector.
6. The consumer starts a simulator and an OpenTelemetry Collector.
7. Deployment outputs are converted into a Markdown connection guide and kept
   locally and in retained object storage.

The infrastructure template owns the short-lived compute environment. The
deploy script owns the retained storage. This separation is intentional: an
ordinary infrastructure teardown removes chargeable VMs and networking while
preserving artifacts and regression evidence for later inspection.

## Provider vocabulary

| Purpose | AWS term | Azure term |
|---|---|---|
| Infrastructure definition | CloudFormation template | ARM template |
| Deployment boundary | CloudFormation stack | Resource group deployment |
| Virtual network | VPC and subnet | VNet and subnet |
| VM firewall | Security group | Network security group |
| Virtual machine | EC2 instance | Azure VM |
| Stable public address | Elastic IP | Public IP resource |
| Object storage | S3 bucket | Storage account and blob containers |
| VM bootstrap completion | CloudFormation wait condition | Custom Script Extension status |
| Generated secret | Secrets Manager secret | ARM secure parameter |
| Template result | Stack output | Deployment output |

These terms differ, but their roles in this repository are deliberately kept
parallel.

## Deployment phases

### 1. Preflight

The deploy script resolves repository-relative paths, checks required command
line tools, reads the parameter file, and validates values before creating
resources. AWS can infer an existing EC2 key-pair name from a supplied PEM file
and can detect the caller's public IPv4 address when the example CIDR remains.

### 2. Artifact packaging

Each component is built as a Python wheel. `wheels.txt` is the authoritative
manifest consumed by the VM installer. The package also contains the shared
runtime scripts from `cloud/azure/scripts`.

PowerShell packagers explicitly write UTF-8 without a byte-order mark and use
LF line endings. This matters because the artifacts are executed by Bash on
Linux even when they were produced on Windows.

### 3. Retained storage

When no storage name is supplied, the deploy script creates a timestamped S3
bucket or Azure storage account. Its name is recorded under `dist/` so cleanup
scripts and later deployments can find it. Generated AWS bucket names use a
hyphen-separated UTC timestamp such as `2026-10-05-17-45-30`. Generated Azure
storage account names keep a compact timestamp because Azure storage account
names cannot contain separator characters. Storage is deliberately outside the
template's normal teardown boundary.

The artifact location and retained result location have different exposure:

- AWS artifacts and results remain private and are fetched through VM IAM roles.
- Azure bootstrap artifacts are readable by the VM extension through blob URLs;
  regression results remain in a private container.

### 4. Infrastructure deployment

AWS validates and deploys `cloud/aws/template.yaml`. Azure submits
`cloud/azure/mainTemplate.json` to an ARM resource-group deployment. Both
templates create network controls before VMs and pass artifact locations into
VM bootstrap commands. AWS requires a pinned regional AMI id and lets EC2
assign private addresses, so a deliberate image replacement does not compete
with the running instance for a hard-coded address.

### 5. VM bootstrap

The shared `install-opamp.sh` installs operating-system prerequisites, stages
the wheel manifest, creates isolated Python virtual environments, and installs
the wheels needed by the VM's role. The role-specific startup script then
creates configuration files and system services.

AWS user data sends an explicit success or failure signal to CloudFormation.
CloudFormation therefore waits for application bootstrap, not merely EC2
creation. Azure's Custom Script Extension provides the corresponding execution
boundary and reports its status through the ARM deployment.

### 6. Outputs and retained evidence

After infrastructure succeeds, the deploy script requests template outputs and
writes them as JSON. `scripts/generate_cloud_connection_guide.py` normalizes the
different AWS and Azure output shapes into one Markdown document containing
service URLs and SSH commands. Both files are uploaded to retained storage.

## Resource ownership

| Resource | Created by | Normal destroy removes it? | Explicit cleanup |
|---|---|---:|---|
| AWS stack resources | CloudFormation | Yes | `cloud/aws/destroy.*` |
| AWS artifact/results bucket | Deploy script | No | `cloud/aws/destroy-bucket.*` |
| Azure VM resource group | ARM/deploy script | Yes | `cloud/azure/destroy.*` |
| Azure retained storage account | Deploy script | No | `cloud/azure/destroy-bucket.*` |
| Locally generated keys and reports | Deploy script | No | Operator-managed under `dist/` |

Storage cleanup scripts are intentionally separate and destructive: deleting a
bucket or storage account also deletes every retained artifact and result in it.
Passing `--all` to a cleanup script removes only generated OpAMP regression
retention storage for the selected provider. AWS matches the generated
`opamp-regression-<account-id>-<yyyy-mm-dd-hh-mm-ss>` bucket prefix in the
current account, while Azure matches the `Project=opamp` and
`Purpose=regression-retention` storage account tags in the selected
subscription.

## Reading failures

| Failure location | Meaning | First place to inspect |
|---|---|---|
| Packaging before cloud deployment | A wheel or local tool failed | Local command output |
| Template validation | IaC syntax or parameter contract failed | CLI validation message |
| VM resource creation | Cloud capacity, permissions, image, or networking failed | Cloud deployment events |
| AWS wait condition | VM exists but application bootstrap failed | Failed stack event and EC2 console output |
| Azure VM extension | VM exists but downloaded script failed | Extension status and VM boot diagnostics |
| Connection-guide generation | Infrastructure succeeded; local post-processing failed | Output JSON and Python error |
| Result upload | Infrastructure succeeded; retained storage write failed | Local result files and storage permissions |

An infrastructure success followed by a guide or upload error does not require
recreating the VMs. The output JSON can be passed to the guide generator again,
then both files can be uploaded to the existing retained location.

## Regression root causes to watch

Use the exact symptom in the GitHub job or retained report to separate cloud
setup issues from application regressions:

| Symptom | Likely root cause | Recovery |
|---|---|---|
| `actions/checkout`, `actions/setup-python`, or another external action is not allowed | The organization permits only actions from repositories owned by `opamp-observe` | Keep the workflow on inline shell steps or use an organization-owned mirror of the action. A GitHub token does not override this policy. |
| `could not read Username for 'https://github.com'` during manual checkout | The replacement checkout step cannot authenticate the fetch | Confirm the workflow has `permissions: contents: read` and passes `GITHUB_TOKEN` through the `http.extraheader` fetch option. |
| `AWS_ROLE_TO_ASSUME secret is required` | The repository secret was not configured, or the main workflow was pointed at AWS before the role existed | Create or update the GitHub OIDC role, store its ARN as the `AWS_ROLE_TO_ASSUME` repository secret, or set `CLOUD_PROVIDER` to `none` until AWS is ready. |
| `uv is required to build cloud package artifacts` | The AWS deployment runner reached the packager without `uv` on `PATH` | Keep the pinned `uv` installation step before `cloud/aws/deploy.sh`. For a local deployment, install `uv` and confirm `uv --version` succeeds. |
| `Unable to discover retained AWS buckets` or `Your session has expired` | The local AWS CLI session expired before `upload-wheels` could find the newest retained bucket | Run `aws login` for AWS login sessions, or use the authentication command required by the active AWS profile, then retry. `--storage-name <bucket>` bypasses discovery but still requires S3 access. |
| `fatal: detected dubious ownership in repository at '/workspace/source'` | A Linux container is reading a checkout owned by the host or GitHub runner user | Register the mounted checkout as a Git `safe.directory` before commands such as `git ls-files`. |
| `env: 'bash\r': No such file or directory` or similar script startup failures | Windows line endings reached a Linux container or VM bootstrap script | Rebuild the cloud artifacts without `SKIP_PACKAGE`, and keep Bash scripts and generated manifests normalized to LF. |
| `ImportError` from a partially initialized `opamp_consumer.abstract_client` | Consumer plugin startup imported plugin configuration while the abstract client module was still initializing | Run `consumer-plugin-startup` locally; keep plugin constants and shared configuration imports out of circular module paths. |
| Playwright reports a missing browser under `/ms-playwright/` and names a different required version | `@playwright/test` and the Playwright Docker image drifted apart | Pin the package version and Docker image tag together, then rerun `config-service-ui-playwright-batch`. |
| The regression pack summary shows only `st001` failed | The provider or consumer scenario failed after the earlier package and plugin probes passed | Inspect `dist/test-reports/st001/<profile>/results.md`, `verify.log`, `summary.json`, and `compose.log` before changing cloud infrastructure. |
| The pack report says `Overall: passed` and the workflow reports an evidence-upload warning | The regression passed, but retained evidence upload failed afterward | Inspect the delimited regression report and upload manifest written to the GitHub step log. AWS CLI exit code `2` usually means a local file was skipped. The AWS workflow treats this as a warning while preserving `status: upload_failed`; standalone uploads remain strict. Binary evidence is not written to stdout. Container-generated evidence must be host-readable before its container is removed; for example, Elastic Heartbeat event files and ST-007's synthetic plaintext-backend evidence originate in private runtime storage and require an explicit evidence-only permission adjustment. |

The runner writes failed command details and evidence tails into
`dist/test-reports/regression-pack/regression-pack-results.md`. The matching
JSON report keeps the full captured stdout and stderr. In cloud runs,
`cloud/run_regression.py` uploads those reports before returning the failed
exit code, so a red GitHub job can still have complete retained evidence.

## Safe reruns

- A stack or deployment in a completed state can be updated in place.
- An AWS stack in `ROLLBACK_COMPLETE` must be deleted before redeployment.
- Reusing retained storage overwrites the current artifact object but preserves
  timestamped regression-result prefixes.
- `SKIP_PACKAGE` or `-SkipPackage` is appropriate only when the existing local
  artifact was built from the intended source and has already been validated.
- Never delete retained storage merely to reset compute infrastructure.

## Regression evidence

Infrastructure deployment proves that the environment bootstrapped; it does
not run the local container regression pack. Run and retain a selected test
with `python cloud/run_regression.py --provider <aws|azure> --only <test-id>`.
The command uploads `dist/test-reports/` even when a test fails, then returns
the test process exit code. Use `--upload-only` after a test was run separately.

AWS reads its default bucket from `dist/aws-artifact-bucket.txt`. Azure reads
its default storage account from
`dist/azure-retention-storage-account.txt`. Each upload uses a new UTC result
set and stores evidence below `<yyyy-mm-dd-hh-mm-ss>/test-reports/`, including
a manifest that records the destination and regression exit status. The
timestamp separators are part of one folder name; they do not create a
year/month/day path hierarchy.

## Release wheel publishing

The developer CLI can publish wheels from the local host or the latest retained
cloud storage resource to a GitHub release:

```text
opamp-dev-cli dev upload-wheels --origin local --release v5.1.0
opamp-dev-cli dev upload-wheels --origin aws --release v5.1.0
opamp-dev-cli dev upload-wheels --origin azure --release v5.1.0
```

GitHub uses `GITHUB_TOKEN`, `GH_TOKEN`, or `--github-token` and replaces
same-name assets on the selected release. AWS first uses the bucket recorded
in `dist/aws-artifact-bucket.txt`; when that marker is absent or empty, it
discovers the newest `opamp-regression-*` bucket by creation time and records
the result locally. Azure defaults to the storage account in
`dist/azure-retention-storage-account.txt` and the private
`opamp-regression-results` container. The command checks
`releases/<release>/wheels/` first and falls back to each provider's deployment
artifacts when that prefix is empty.

Use `dev push-to-cloud --origin <aws|azure> --release <name>` to send the latest
local wheels in the other direction. Cloud pushes store wheels below
`releases/<release>/wheels/`. Use `--storage-name` to choose a different bucket
or storage account and `--dry-run` to verify a transfer before running it.

## Main workflow cloud control

OCI mode uses a Terraform-provisioned Always Free ARM64 GitHub runner to run
the complete container regression pack. Its provisioning and enrollment are
documented in the [OCI runner guide](oci/readme.md). Set `CLOUD_PROVIDER=oci`
or choose `oci` at manual dispatch after the runner is online. The optional
`OCI_REGRESSION_ONLY` and `OCI_REGRESSION_SKIP` variables select scenario IDs.

`.github/workflows/main_fluent-opamp.yml` uses the `CLOUD_PROVIDER` GitHub
repository variable to select deployment behavior for pushes to `main`:

| `CLOUD_PROVIDER` | Behavior |
|---|---|
| `azure` | Deploy the existing `fluent-opamp` Azure Web App |
| `aws` | Deploy the AWS CloudFormation regression environment and run the retained regression flow |
| `oci` | Run the full container regression pack on the pre-enrolled OCI runner |
| `none` | Complete the build without requesting cloud credentials |
| unset | Use the build-only `none` flow for pushes and manual `configured` runs |

To run regression on the local GitHub runner instead of AWS, set
`CLOUD_PROVIDER=none` and dispatch the reviewed commit through the private CI
workflow. The [local runner guide](../docs/dev/local_runner.md) gives the
runner start command, `regression-pack` dispatch command, and artifact retrieval
steps. The local runner is registered to `opamp-private-ci`, so this public
workflow cannot select it directly.

A manual workflow run can select `azure`, `aws`, `oci`, or `none` directly. Selecting
`configured` applies the repository variable when it exists and otherwise
performs the build-only `none` flow.

Pushes that change only Markdown files, documentation directories,
`github-landingpage/`, or `quick-references/` do not start this application
workflow, so its build, deployment, and regression jobs are omitted. Changes
under `docs/` continue to start the dedicated `Build and deploy GitHub Pages`
workflow. If a push contains any non-documentation change, the application
workflow runs normally. Manual runs remain available regardless of changed
paths.

The shared GitHub OIDC helper at
`cloud/aws/scripts/configure_github_oidc_role.py` can configure either provider
by passing `--cloud-provider aws` or `--cloud-provider azure`. With
`--configure-github`, it writes the provider-specific repository secrets and
variables through GitHub's REST API. Azure mode uses the existing
`AZUREAPPSERVICE_CLIENTID_*`, `AZUREAPPSERVICE_TENANTID_*`, and
`AZUREAPPSERVICE_SUBSCRIPTIONID_*` secrets, plus optional `AZURE_APP_NAME` and
`AZURE_RESOURCE_GROUP` variables. AWS mode requires the `AWS_ROLE_TO_ASSUME`
secret and the `AWS_KEY_NAME`, `AWS_ADMIN_SOURCE_CIDR`, and pinned regional
`AWS_AMI_ID` repository variables.
`AWS_REGION`, `AWS_STACK_NAME`, `AWS_INSTANCE_TYPE`, `AWS_NAME_PREFIX`, and
`AWS_ARTIFACT_BUCKET` are optional AWS repository variables.
`AWS_REGRESSION_ONLY` and `AWS_REGRESSION_SKIP` can contain space-separated
regression test ids when the merge flow should run a focused subset instead of
the full pack. `AWS_REGRESSION_CONTINUE_ON_FAILURE` can be set to `true` to
keep collecting later test evidence after an earlier test fails. Keep
`CLOUD_PROVIDER` unset or set it to `none` when pushes to `main` should stay
build-only. Set it to a cloud provider only after that provider's OIDC
resources and required repository variables are ready. The CloudFormation
execution-role secret remains optional.

## Generated local files

| Path | Purpose |
|---|---|
| `dist/opamp-cloud-artifacts.tar.gz` | AWS artifact archive |
| `dist/cloud-azure-artifacts/` | Azure artifact directory |
| `dist/aws-artifact-bucket.txt` | Latest AWS retained bucket name |
| `dist/azure-retention-storage-account.txt` | Latest Azure retained account name |
| `dist/aws-key-pairs/` | Private keys created by the AWS deploy script |
| `dist/*-regression-results/<timestamp>/` | Output JSON and connection guide |
| `dist/test-reports/` | Local regression evidence uploaded by `cloud/run_regression.py` |

Treat private keys and deployment outputs as operational data. They are ignored
by source control and should be protected according to the environment's access
policy.
