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

# OpAMP Provider

Quart-based OpAMP server skeleton and web UI.

Third-party clients can use the versioned [provider OpenAPI specification](../docs/provider_openapi.json)
for the management, tool, and metrics HTTP APIs. The OpAMP protocol transport is
documented separately.

## Table of Contents

- [Developer quickstart (source checkout)](#developer-quickstart-source-checkout)
- [Run scripts](#run-scripts)
- [Configuration](#configuration)
- [Fields](#fields)
- [Human-In-Loop Approval Workflow](#human-in-loop-approval-workflow)
- [State Persistence and Restore](#state-persistence-and-restore)
- [CLI Overrides](#cli-overrides)
- [Running As A Service/Daemon](#running-as-a-servicedaemon)
- [Custom Actions](#custom-actions)
- [Web UI](#web-ui)
- [Optional Bearer Authentication](#optional-bearer-authentication)
- [IdP Settings Illustration](#idp-settings-illustration)
- [Shutdown API](#shutdown-api)

For product installation from wheels, including the core-only provider and
provider-with-UI scenarios, use the
[Product Installation Guide](../docs/installation.md). The quickstart below is
for developers working from a provider source checkout.

## Developer quickstart (source checkout)

```bash
uv sync --extra dev
```

Generate protobufs (optional; auto-generated on first import):

```bash
uv run python -m opamp_provider.proto.ensure
```

Run the server:

```bash
uv run python -m opamp_provider.server --port 4320
```

Installed CLI command:

```bash
opamp-provider --config-path ./config/opamp.json --port 4320
```

Packaging note:

- the provider runtime command `opamp-provider` is separate from the workspace launcher `opamp-cli`
- provider wheel builds warn when `opamp-cli` is not detected in the workspace or active Python environment
- the provider declares `opamp-shared` as a runtime dependency; local `uv`
  commands resolve it from `../shared`, while published installations resolve
  the independently released wheel
- install/deploy `opamp-cli` separately if you want the guided start/stop and status tooling

Version/help:

```bash
opamp-provider --version
opamp-provider --help
```

## Run scripts

Helper scripts live in `scripts/` at the repo root:

- Windows CMD: `scripts/run_opamp_server.cmd`
- Bash: `scripts/run_opamp_server.sh`

Both scripts write logs to `logs/opamp_server.log` and rotate it on startup.
If `logs/` does not exist yet, the scripts create it when logging starts.
For MCP client setup wrappers/canonical script usage, FastMCP client role, and
command-line parameters, see `../mcp/README.md`.

## Configuration

The provider reads `opamp.json` from the repo `config/` folder by default. You can override the
config file location with the `OPAMP_CONFIG_PATH` environment variable.

Provider configuration variants are also available in `config/`:

- `config/opamp.json`: default development config with embedded config editor, catalog, and client config generator UI
- `config/opamp.provider-with-editor-service.json`: provider plus embedded config editor UI
- `config/opamp.provider-with-editor-and-catalog-services.json`: provider plus embedded config editor and catalog UI
- `config/opamp.provider-with-client-config-generator-service.json`: provider plus embedded schema-driven client config generator UI

Example alternate launch:

```bash
opamp-provider --config-path ./config/opamp.provider-with-editor-and-catalog-services.json
```

Example `opamp.json`:

```json
{
  "provider": {
    "delayed_comms_seconds": 60,
    "significant_comms_seconds": 300,
    "webui_port": 8080,
    "minutes_keep_disconnected": 5,
    "retryAfterSeconds": 30,
    "client_event_history_size": 50,
    "log_level": "INFO",
    "opamp_message_log": {
      "enabled": false,
      "file_path": "logs/opamp-messages.jsonl",
      "max_bytes": 10485760,
      "backup_count": 5
    },
    "default_heartbeat_frequency": 30,
    "latest_docs_url": "https://htmlpreview.github.io/?https://raw.githubusercontent.com/opamp-observe/opamp-core/main/github-landingpage/index.html",
    "human_in_loop_approval": false,
    "allow-mcp": false,
    "opamp-use-authorization": "none",
    "ui-use-authorization": "none",
    "state_persistence": {
      "enabled": true,
      "state_file_prefix": "runtime/opamp_server_state",
      "retention_count": 5,
      "flush_mode": "graceful_shutdown",
      "autosave_interval_seconds_since_change": 600
    },
    "tls": {
      "enabled": true,
      "cert_file": "certs/provider-server.pem",
      "key_file": "certs/provider-server-key.pem",
      "trust_anchor_mode": "none"
    }
  }
}
```

### Fields

- `provider.delayed_comms_seconds` (integer, optional, default `60`)
  Time in seconds before a client is marked delayed (amber).
- `provider.significant_comms_seconds` (integer, optional, default `300`)
  Time in seconds before a client is marked significantly delayed (red).
- `provider.webui_port` (integer, optional, default `8080`)
  Port for the provider UI and HTTP server.
- `provider.minutes_keep_disconnected` (integer, optional, default `30`)
  Minutes to retain disconnected clients before purging. Disconnections are
  purged during UI refresh at half this interval.
- `provider.retryAfterSeconds` (integer, optional, default `30`)
  Retry delay (in seconds) used when the server responds with an unavailable error.
- `provider.client_event_history_size` (integer, optional, default `50`)
  Maximum number of retained client history events.
- `provider.log_level` (string, optional, default `INFO`)
  Provider log level name (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`).
  Level names are resolved via Python `logging`.
- `provider.opamp_message_log` (object, optional)
  Enable a separate JSONL record of parsed `/v1/opamp` HTTP and WebSocket messages.
  Each line contains a UTC `timestamp`, `direction` (`AgentToServer` or
  `ServerToAgent`), and protobuf `payload` in JSON form. Protobuf byte fields
  are base64 encoded, including `custom_message.data`. The file can contain
  configuration and credential material, so restrict access to it. The default
  is disabled. `file_path` defaults to `logs/opamp-messages.jsonl` relative to
  the selected OpAMP config file; `max_bytes` defaults to 10 MiB and
  `backup_count` to five rotated files. Both rotation values must be positive.
  `OPAMP_PROVIDER_MESSAGE_LOG_ENABLED`, `OPAMP_PROVIDER_MESSAGE_LOG_FILE_PATH`,
  `OPAMP_PROVIDER_MESSAGE_LOG_MAX_BYTES`, and
  `OPAMP_PROVIDER_MESSAGE_LOG_BACKUP_COUNT` override the JSON values.
- `provider.default_heartbeat_frequency` (integer, optional, default `30`)
  Default heartbeat interval assigned to clients.
- `provider.latest_docs_url` (string, optional, default landing-page preview URL)
  Redirect target URL for `GET /doc-set`.
- `provider.human_in_loop_approval` (boolean, optional, default `false`)
  Requires unknown agents to be reviewed in the Pending Approval workflow before they are accepted.
  This setting can be updated in the UI via Global Settings -> Server Settings.
- `provider.allow-mcp` (boolean, optional, default `false`)
  Controls whether the Streamable HTTP MCP route at `/mcp` is available.
  When `false`, `/mcp` and descendants are rejected even if the provider has other MCP transports enabled.
- `provider.opamp-use-authorization` (string, optional, default `"none"`)
  OpAMP transport authorization mode for `/v1/opamp` HTTP and WebSocket:
  - `none`: no OpAMP bearer-token enforcement.
  - `config-token`: require `Authorization: Bearer <token>` and compare against the
    `OPAMP_AUTH_STATIC_TOKEN` environment variable (this token is not read from `opamp.json`).
  - `idp`: require bearer token and validate as JWT using IdP settings
    (`OPAMP_AUTH_JWT_ISSUER`, `OPAMP_AUTH_JWT_AUDIENCE`, optional `OPAMP_AUTH_JWT_JWKS_URL`,
    `OPAMP_AUTH_JWT_LEEWAY_SECONDS`).
- `provider.ui-use-authorization` (string, optional, default `"none"`)
  Non-OpAMP authorization mode for HTTP and MCP transport routes (for example `/tool`, `/sse`,
  `/messages`, `/mcp` when enabled, `/api`, `/ui`, `/help`, `/doc-set`):
  - `none`: no non-OpAMP bearer-token enforcement.
  - `config-token`: require `Authorization: Bearer <token>` and compare against the
    `UI_AUTH_STATIC_TOKEN` environment variable (this token is not read from `opamp.json`).
  - `idp`: require bearer token and validate as JWT using IdP settings
    (`UI_AUTH_JWT_ISSUER`, `UI_AUTH_JWT_AUDIENCE`, optional `UI_AUTH_JWT_JWKS_URL`,
    `UI_AUTH_JWT_LEEWAY_SECONDS`).
- `provider.tls` (object, optional)
  TLS listener configuration for the single provider listener.
  If this section is omitted, provider runs HTTP-only.
  - `provider.tls.enabled` (boolean, optional, default `true` when `provider.tls` exists)
    Controls whether TLS is active. Set to `false` to force HTTP-only mode while keeping TLS file settings in config.
  - `provider.tls.cert_file` (string, required when `provider.tls.enabled=true`)
    Path to PEM server certificate file.
  - `provider.tls.key_file` (string, required when `provider.tls.enabled=true`)
    Path to PEM server private key file.
  - `provider.tls.trust_anchor_mode` (string, optional, default `"full_chain_to_root"`)
    Allowed values: `none`, `partial_chain`, `full_chain_to_root`.
    This value is validated for config consistency in the current phase.
    `scripts/run_opamp_server.* --https` sets this to `none` for local self-signed usage.
- `provider.state_persistence` (object, optional)
  Runtime state snapshot persistence configuration.
  - `provider.state_persistence.enabled` (boolean, optional, default `false`)
    Enables persistent runtime snapshots when `true`.
  - `provider.state_persistence.backend` (string, optional, default `"file"`)
    Selects `file` for JSON snapshots or `database` for SQLite snapshots. The
    `OPAMP_PROVIDER_STATE_BACKEND` environment variable overrides this setting.
  - `provider.state_persistence.database_path` (string, optional, default `"runtime/opamp_server_state.sqlite3"`)
    SQLite file location for the `database` backend. Relative paths resolve from
    the config file directory. `OPAMP_PROVIDER_STATE_DATABASE_PATH` overrides it.
  - `provider.state_persistence.state_file_prefix` (string, optional, default `"runtime/opamp_server_state"`)
    Prefix used for timestamped snapshot files (`<prefix>.<YYYYMMDDTHHMMSSZ>.json`).
    The parent folder is created automatically when a snapshot is saved (for example,
    `server-state/` when `state_file_prefix` is `server-state/opamp_server_state`).
  - `provider.state_persistence.retention_count` (integer, optional, default `5`)
    Number of most-recent snapshots to keep.
  - `provider.state_persistence.flush_mode` (string, optional, default `"graceful_shutdown"`)
    Initial flush strategy; current implementation writes on graceful shutdown and autosave checkpoints.
  - `provider.state_persistence.autosave_interval_seconds_since_change` (integer, optional, default `600`)
    Autosave interval in seconds for non-heartbeat OpAMP state changes.

## Human-In-Loop Approval Workflow

When `provider.human_in_loop_approval` is enabled:

- Unknown agents are not added directly to the active client list.
- Their first payload is translated into a pending client record and stored in a pending-approval list.
- If payload-to-client transformation fails, the agent UID is added to a blocked list.
- Blocked agents are rejected on both HTTP and WebSocket transports.

The web UI displays a `Pending Approval` count in the top metadata bar.
Selecting it opens an approval dialog with:

- UID
- instance ID
- IP
- agent type/version
- host type
- accept/block decision per row (default `block`) and set-all controls

Submitting `OK` moves accepted agents into the active client list and adds blocked entries to the blocked list.

Related API endpoints:

- `GET /api/approvals/pending`
- `POST /api/approvals/pending`

## State Persistence and Restore

When `provider.state_persistence.enabled=true`, provider can write and restore runtime snapshots.
The proposed layout for a future key value backend is documented in the
[provider state key value schema](../docs/provider_state_key_value_schema.md).

- File snapshot naming: `<state_file_prefix>.<YYYYMMDDTHHMMSSZ>.json` (UTC suffix).
- Database snapshots live in one SQLite file and use IDs such as `sqlite:1`.
- Snapshot retention: newest `retention_count` snapshots are retained (default `5`).
- Blocked-agent snapshot payload is allowlisted to `instance_uid`, `ip`, and `blocked_at`.
- On restore, unknown persisted attributes are ignored; missing attributes are initialized with compatibility defaults and restore can queue a force-resync request for incomplete restored clients with valid UIDs.
- Global Settings -> Server Settings includes a `Save State Now` button for manual snapshot writes.
- The Global Settings state folder controls the JSON file backend; configure the
  SQLite location with `database_path` in the OpAMP config or its environment override.

Restore CLI usage:

```bash
opamp-provider --config-path ./config/opamp.json --restore
```

Restores the latest snapshot from the selected backend. For the database backend,
pass a `sqlite:<id>` value to restore a specific snapshot.

```bash
opamp-provider --config-path ./config/opamp.json --restore ./runtime/opamp_server_state.20260409T103000Z.json
```

Restores from an explicit snapshot file path.

If restore fails (missing/unreadable/corrupt/incompatible file), provider logs the error and continues startup with empty/default in-memory state.

Manual snapshot API (used by the UI button):

```text
POST /api/settings/state/save
```

## CLI Overrides

You can override selected config values at runtime:

- `--config-path` overrides the config file location.
- `--diagnostic` enables diagnostic-only UI/API features and forces `DEBUG` logging for local troubleshooting.
- `--port` overrides `provider.webui_port`.
- `--log-level` overrides `provider.log_level`.
- `--restore` restores from latest snapshot for the configured `state_file_prefix`.
- `--restore <snapshot_file>` restores from an explicit snapshot file path.
- `--register-plugin <source>` installs a packaged provider plugin from a local folder, wheel, or HTTP(S) wheel URL, then exits.
- `--unregister-plugin <source>` uninstalls a plugin registered from the same source, then exits.

Plugin source folders need Python packaging metadata. A provider plugin package must
declare a callable in `[project.entry-points."opamp_provider.plugins"]` in its
`pyproject.toml`. The callable receives the Quart app and registers its routes or
features. Installed plugin callbacks are loaded at provider startup alongside
`component-entry-points.quart`. Restart the provider after either plugin action.
Packages declaring only `opamp_provider.custom_commands` entry points are also
accepted; those commands are discovered by the provider's command registry.

```toml
[project.entry-points."opamp_provider.plugins"]
my_feature = "my_provider_plugin.integration:register_feature"
```

```powershell
opamp-provider --register-plugin ./plugins/my-provider-plugin
opamp-provider --unregister-plugin ./plugins/my-provider-plugin
opamp-provider --register-plugin ./dist/my_provider_plugin-1.0-py3-none-any.whl
opamp-provider --register-plugin https://example.org/my_provider_plugin-1.0-py3-none-any.whl
```

Run these commands using the same Python environment as the provider. The source
used to unregister can be the original relative folder path, wheel path, or URL.
Uninstalling a package that supplies both provider and consumer plugins removes
both from that environment.

## Running As A Service/Daemon

For Linux `systemd` and Windows service examples for provider and consumer deployments (and consumer launch permissions for Fluent Bit/Fluentd), see:

- `../docs/service_daemon_setup.md`

## Custom Actions

For the shared provider+consumer guide on implementing and deploying custom actions:

- `https://github.com/opamp-observe/opamp-custom-command-null/blob/main/docs/template.md`

Separately installed custom commands register a factory or zero-argument class in the
`opamp_provider.custom_commands` entry-point group. The object implements
`opamp_provider.custom_commands.CustomCommandABC`: `command_id` selects it,
`capability` is the raw reverse-FQDN, `validate(parameters)` checks typed input,
`build_message(agent_id, request)` produces a `CustomMessage`, and the optional
`handle_result(agent_id, message)` receives authenticated results. The provider
publishes installed capabilities and metadata alongside built-in commands.
The bundled ChatOps and shutdown commands use this same entry-point group through
factories in `builtin_custom_commands.py`. Their legacy pair requests continue to
use the existing queue record and wire format; identifier-based requests use the
installed-command validation path.
An extension may override the optional `version` property to display a command
specific version in Global Settings. Otherwise the Version tab uses its Python
distribution version when unambiguous, then the core provider package version.

`POST /api/clients/<client_id>/commands` accepts
`{"command_id":"sample-installed-command","parameters":{...}}` for an installed
command after that client advertises its capability. The provider stores the
implementation-built request and sends it in `ServerToAgent.custom_message` at the
next check-in. HTTP and WebSocket `AgentToServer.custom_message` results reach the
registered implementation using the authenticated client ID. The implementation
owns request IDs, result interpretation, and any separate history storage. Existing
pair-based built-in commands retain their wire format. Component entry points
register any extension API or UI routes under the provider's normal route auth.

The client Summary tab lists supported custom commands by matching the agent's
reported capability FQDNs with installed provider command metadata. It displays
the provider's command label for each match; a command installed only on the
provider is not shown as supported by that client. The Summary tab places Last
Channel, Capabilities, and Supported Custom Commands in a three-column row when
there is room, and stacks them on narrow screens.

For example, a separately built wheel can declare:

```toml
[project.entry-points."opamp_provider.custom_commands"]
sample_command = "sample_provider.command:create_command"
```

## Web UI

- Console: `http://localhost:8080/ui`
- Help: `http://localhost:8080/help`
- Optional catalog UI (when enabled): `http://localhost:8080/catalog`
- Optional catalog help page (when enabled): `http://localhost:8080/catalog/help`
- The help page includes the server component version generated from git commit/date metadata.
- Global Settings → Version shows the `opamp-server` package version and every installed custom command with its version. In a source checkout, the package version comes from `provider/pyproject.toml`, which `opamp-cli dev-version-bump` updates.
- Footer `Latest docs` links in the HTML pages go via `http://localhost:8080/doc-set`.
- By default, that provider redirect points at the published landing page preview URL from `provider.latest_docs_url`.
- Starting the provider with `--diagnostic` enables the `server-opamp-config` settings tab and other diagnostic-only endpoints used for local inspection/testing.
- JavaScript asset mode is controlled by `APP_ENABLE_DEV_FEATURES`:
  - truthy (`1`, `true`, `yes`, `on`): prefer readable source files
  - otherwise: prefer compacted files
- Provider UI asset compaction covers:
  - `web_ui_state.js`
  - `web_ui_functions.js`
  - `web_ui_framework.js`
  - `web_ui_bindings.js`
- Each source asset has a matching compacted file with the `.mini.js` suffix.
- If preferred assets are unavailable, provider falls back to available assets and logs a warning that the flag preference could not be honored.
- Minification workflow details are documented in `../docs/dev/minification_process.md`.
- Provider feature dropdown entries are configuration-driven from top-level `component-entry-points.quart` entries that provide `label` and `url` values.
- Provider can embed additional Quart components at startup via `component-entry-points.quart` entrypoints (for example config-service integration).
- The Client Config Generator is enabled with the same entry-point mechanism and exposes schema, list, load, validation, save, UI, and static-help routes only when its component entry is enabled.
- Provider catalog feature is configured under top-level `opamp.config_catalog` and scans configured folders/extensions for metadata columns derived from top comment lines (`config-service: key=value`).
- Embedded feature pages such as Config Editor, Config Catalog, and Client Config Generator show provider navigation in their headers; standalone deployments hide provider-only navigation.
- All provider HTTP responses, including embedded component pages, redirects, and errors, send `Content-Security-Policy: frame-ancestors 'none'; form-action 'self'`, a strict `Content-Security-Policy-Report-Only` migration policy, `X-Frame-Options: DENY`, and `X-Content-Type-Options: nosniff`. The report-only policy surfaces incompatible resources without blocking them. Gateways must preserve or enforce the same policy; see `../docs/api_gateway_requirements.md`.
- The main client table renders column filters directly beneath the headings.
- Text filters update immediately for free-text columns such as service instance ID and host fields.
- Connection status, health status, config version, host type, and host version use multi-select dropdown filters populated from the currently loaded table data.
- `Show Columns` / `Hide Columns` controls optional columns including `Health Status` and `First Registered`.
- The summary dialog uses `Connection Status` and `Health Status` labels consistently with the main table.

The UI includes a shutdown button that prompts for confirmation and calls the shutdown API.

## Optional Bearer Authentication

Authorization mode is config-driven and defaults to disabled (`none`) for both surfaces.
`opamp.json` selects each mode, while secrets/IdP settings are read from environment variables.

- `provider.opamp-use-authorization` controls `/v1/opamp` HTTP and WebSocket auth.
- `provider.ui-use-authorization` controls non-OpAMP HTTP and MCP/WebSocket auth.
- `provider.allow-mcp=false` keeps direct `/mcp` access disabled even when `/sse` or `/messages`
  transports remain available.
- `config-token` mode uses static token env vars:
  - OpAMP: `OPAMP_AUTH_STATIC_TOKEN`
  - Non-OpAMP: `UI_AUTH_STATIC_TOKEN`
- `idp` mode uses JWT env vars:
  - OpAMP: `OPAMP_AUTH_JWT_*`
  - Non-OpAMP: `UI_AUTH_JWT_*`

### IdP Settings Illustration

`opamp.json` selects independent auth modes for OpAMP and non-OpAMP routes:

```json
{
  "provider": {
    "opamp-use-authorization": "idp",
    "ui-use-authorization": "idp"
  }
}
```

Environment variables provide JWT validation settings for each surface:

```bash
# OpAMP transport JWT settings:
export OPAMP_AUTH_JWT_ISSUER='http://127.0.0.1:8081/realms/opamp'
export OPAMP_AUTH_JWT_AUDIENCE='opamp-mcp'
export OPAMP_AUTH_JWT_JWKS_URL='http://127.0.0.1:8081/realms/opamp/protocol/openid-connect/certs'
export OPAMP_AUTH_JWT_LEEWAY_SECONDS='30'

# Non-OpAMP JWT settings:
export UI_AUTH_JWT_ISSUER='http://127.0.0.1:8081/realms/opamp'
export UI_AUTH_JWT_AUDIENCE='opamp-ui'
export UI_AUTH_JWT_JWKS_URL='http://127.0.0.1:8081/realms/opamp/protocol/openid-connect/certs'
export UI_AUTH_JWT_LEEWAY_SECONDS='30'
```

At runtime, provider behavior is:

1. `provider.opamp-use-authorization=idp` enables bearer-token enforcement on `/v1/opamp`.
2. `provider.ui-use-authorization=idp` enables bearer-token enforcement for non-OpAMP HTTP and MCP/WebSocket routes.
3. `provider.allow-mcp=false` still blocks `/mcp` even when non-OpAMP auth would otherwise allow it.
4. `OPAMP_AUTH_JWT_*` defines OpAMP JWT validation; `UI_AUTH_JWT_*` defines non-OpAMP JWT validation.
5. Requests without a valid token are rejected (`401`/`403`).

See [docs/authentication.md](../docs/authentication.md) for full setup, Keycloak Docker script usage, and MCP token examples.

## Shutdown API

```
POST /api/shutdown
{"confirm": true}
```
