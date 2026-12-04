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

# Container Regression Pack

The container regression pack is the project-level end-to-end regression
process for Docker-backed tests. Run it from the repository root:

```bash
python tests/test-containers/run_regression_pack.py
```

List available tests without running them:

```bash
python tests/test-containers/run_regression_pack.py --list
```

Reports are written to:

```text
dist/test-reports/regression-pack/
```

## Included Tests

| Test id | Coverage |
|---|---|
| `component-wheel-deployment` | Starts from a clean container filesystem, builds every Python component wheel, installs each wheel into its own fresh virtual environment, runs `pip check`, imports primary modules, and verifies declared scripts and entry points. |
| `client-config-generator-service-deployment` | Verifies an enabled provider component entry registers the generator UI and menu metadata, while a disabled entry leaves both unavailable. |
| `opamp-cli-standalone-deployment` | Builds and installs only the `opamp-cli` wheel in a clean image, proves the developer package/module/executables are absent, and verifies `--help` and `list` do not present `dev` or `dev-tests`. |
| `consumer-plugin-startup` | Builds and runs the consumer plugin startup container. It checks `fluentbit`, `fluentd`, `elastic_agent`, `elastic_heartbeat`, and `simulator` plugin selection, config loading, plugin-specific config processing, and client initialization. |
| `opamp-consumer-deployment-smoke` | Builds the current consumer wheel, builds the deployment test container, then runs Fluent Bit, Fluentd, and Elastic Heartbeat smoke-only deployments through wheel install, consumer plugin entry-point verification, and config staging. |
| `agent-shutdown-e2e` | Starts the provider and runs Fluent Bit, Fluentd, Elastic Agent, Elastic Heartbeat, Vector, and simulator consumers in sequence. A headless browser issues **Shutdown Agent** from the provider UI; the verifier confirms command dispatch, provider disconnect state, clean consumer exit, and disappearance of the consumer and each applicable managed-agent process. |
| `st001` | Runs the ST-001 provider/consumer simulator socket and HTTP container scenarios. |
| `st002` | Runs the ST-002 provider/consumer simulator socket and HTTP container scenarios. |
| `st004` | Runs the ST-004 provider/consumer Keycloak authorization container scenario. |
| `st004b` | Runs the ST-004B no-auth, static-token scope-separation, MCP-disabled, JWT-negative, and TLS profiles. |
| `st007` | Runs credentials-manager unit/API coverage, definition validation, assignment and reconciliation, sensitive-storage separation, assigned-only provider delivery to two live simulators, unavailable-provider JSONL fallback, and the browser author/assign/apply workflow. |
| `st009` | Runs launcher safety and failure tests plus a real ten-simulator provider scale and clean-disconnect scenario. |
| `st010` | Runs CLI lifecycle/config tests, builds and clean-installs all wheels, builds sdists, generates SBOMs, and checks installed help/version commands. |
| `st011` | Runs provider MCP gates/protocol/auth, target config generation, and broker discovery/proxy behavior with local Slack and LLM doubles. |
| `vector-plugin-e2e` | Starts a provider and Vector-backed consumer, then verifies the provider can see the Vector plugin reporting health and the Vector self-monitoring config writes output. |
| `config-service-ui-playwright-batch` | Builds the Config Service wheel, builds the Playwright batch container, starts Config Service in-container, and runs chapter YAML validation through Playwright. |

The pack stops on the first failing test by default. Use
`--continue-on-failure` to collect outcomes for the remaining tests.

The `agent-shutdown-e2e` case typically takes 4-7 minutes on a warm developer
machine. A cold run typically takes 15-30 minutes because it downloads the
Playwright and upstream agent images. Run it alone with:

```bash
python tests/test-containers/run_regression_pack.py --only agent-shutdown-e2e
```

Generated build and evidence artifacts are kept under:

- `dist/consumer/`
- `dist/test-reports/component-wheel-deployment/`
- `dist/test-reports/opamp-cli-standalone-deployment/`
- `dist/test-reports/st007/`
- `config-service/dist/`
- `dist/test-reports/`

## Retain Results In Cloud Storage

When AWS or Azure has been deployed through `cloud/`, run the pack through the
provider-neutral command to upload all generated reports after execution:

```bash
python cloud/run_regression.py --provider aws --only st001
python cloud/run_regression.py --provider azure --only st001
```

The command reads the retained storage name generated by deployment and uploads
the report tree beneath a new hyphen-separated UTC timestamp folder name. Add
`--upload-only` to publish a pack that was run separately. See the [cloud
operator guide](../../cloud/operator_guide.md#regression-evidence) for the
storage layout and failure behavior.

The [OCI runner](../../cloud/oci/readme.md) runs this same complete pack from
the main workflow when `cloud_provider=oci` is selected. It archives detailed
evidence on the runner VM and writes the Markdown report to the GitHub job
summary.

## Troubleshooting Lessons

Start with `dist/test-reports/regression-pack/regression-pack-results.md`.
Failed tests include the command, exit code, captured output tails, and nearby
evidence files so the Markdown report can be read directly from a GitHub
failure log. Use the JSON report in the same directory when the complete
stdout or stderr stream is needed.

Watch for these recurring root causes:

| Area | Symptom | What to check |
|---|---|---|
| Mounted checkout ownership | `fatal: detected dubious ownership in repository at '/workspace/source'` | Scenario `prepare-source.sh` scripts must mark the mounted checkout as a Git `safe.directory` before using `git ls-files`. |
| Windows line endings | `bash\r` or shell parse errors inside Linux containers | Rebuild generated artifacts and keep shell scripts normalized to LF before they are copied into containers or cloud VMs. |
| Python launcher differences | `python3` is missing on Windows-hosted shells | Use the repository Python resolver or `py -3` from PowerShell when invoking pack commands on Windows. |
| Consumer plugin imports | `ImportError` from a partially initialized consumer module | Run `consumer-plugin-startup` first; plugin config imports should not create cycles with abstract client constants. |
| Playwright browser image drift | Browser executable missing under `/ms-playwright/` | Keep `config-service/package.json` Playwright version and every Playwright Docker image tag on the same version. |
| ST scenario failures | Pack passes setup tests, then fails an `stNNN` entry | Read that scenario's `results.md`, `verify.log`, `summary.json`, and any compose log before rerunning the whole pack. |

Use `--only <test-id>` for focused reproduction and `--continue-on-failure`
when the priority is to collect evidence for later tests after the first
failure.
