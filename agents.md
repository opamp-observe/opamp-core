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

# Agent Instructions

- Do not use single-letter variable names.
- set log level to debug
- every non-generated source file should include an Apache 2.0 license header with attribution to opamp.info; use `license.txt` at the project root as the canonical reference
- add code comments for all methods, focus on what gets done, why, and describe the parameters
- all classes should have a description of their purpose
- all class member attributes should have their values described
- all code should be covered with unit tests
- avoid magic numbers and strings
- import blocks should be sorted
- when string literals are used as keys in dictionaries, structured payloads, extension maps, or API response objects, define them as named constants instead of inlining them at the use site
- if a component includes logic for Python-served endpoints, its component name should use the `*-service` suffix
- markdown file names should use lowercase snake_case
- Playwright test prompt documents should follow the template defined in `tests/playwright-test-prompt-template.md` (workspace path `D:\dev\opamp\tests\playwright-test-prompt-template.md`)
- content under `dev-notes/` is internal working material and must never be cross referenced from formal documentation (`README.md`, `docs/`, `provider/README.md`, `consumer/README.md`, `consumer-sim/README.md`, `agent_broker/docs/`, or public help pages)
- when adding or updating release notes, identify any recommendations, follow-up work, or future enhancements and add or update the corresponding item in `docs/roadmap/` in the same change; release notes must not be the only record of planned work

## Provider HTTP API Contract

- `docs/provider_openapi.json` is the public OpenAPI contract for provider-owned HTTP management routes under `/api/`, `/tool`, and `/metrics`. The OpAMP wire protocol at `/v1/opamp`, MCP transport, browser assets, and optional embedded service APIs are outside this contract.
- Whenever a covered endpoint is added, removed, or changed, update the OpenAPI path, method, parameters, request body, response status codes and schemas, authorization behavior, and configuration gates in the same change. Keep `docs/endpoints.md` aligned with the route inventory.
- Every change to the public API contract must update `info.version` according to Semantic Versioning: increment MAJOR for incompatible changes (removed or renamed paths/fields, changed field types, newly required inputs, or stricter validation), MINOR for backward-compatible additions (new endpoints or optional fields), and PATCH for compatible fixes or documentation clarifications. The API version is independent of the provider package version.
- Keep `info.version` equal in `docs/provider_openapi.json` and `provider/src/opamp_provider/mcptool/tool_openapi_spec.json`; bump both on every covered API contract change. When `/tool` changes, update its paths and schemas in both documents.
- Run `provider/tests/test_provider_openapi_spec.py` with the changed endpoint tests; its route and schema checks must pass before merging. Run the full repository security gate for cross-component API changes.

## Python Module Baseline

- Every packaged Python module must expose a dev dependency set.
- Every packaged Python module should keep its packaging metadata in `pyproject.toml` with a `[project]` section.
- Standard packaging metadata baseline for Python modules:
  - `requires-python = ">=3.12"` for core distributions
  - `authors = [{ name = "..." }]` by default; omit author email addresses from `pyproject.toml` unless there is an explicit release requirement to publish one
  - `[project.scripts]` for installable entry points when the module is executable
  - `[project.urls]` with:
    - `Repository`
    - `Homepage`
    - `Blog`
  - `license = "Apache-2.0"` using the non-deprecated PEP 639 SPDX expression form
  - module-specific `keywords = [...]`
- Standard dev tool baseline:
  - `pylint>=3.0`
  - `ruff>=0.15.0`
  - `pytest>=8.0`
  - `pytest-cov>=7.0.0`
  - add `pytest-asyncio>=0.23` when the module has async tests
- Standard `pyproject.toml` quality baseline for Python modules:
  - `[tool.pytest.ini_options]`
  - `addopts` should include the shared coverage baseline where practical:
    - `-s`
    - `--cov=<module package>`
    - `--cov-report=term-missing`
    - `--cov-report=xml:coverage.xml`
    - `--cov-branch`
  - `testpaths = ["tests"]`
  - `[tool.coverage.run]`
  - `branch = true`
  - module-specific `source = [...]`
  - `[tool.coverage.report]`
  - `show_missing = true`
  - `skip_covered = false`
  - `precision = 2`
  - `exclude_lines = ["pragma: no cover", "if __name__ == .__main__.:"]`
  - `[tool.ruff]`
  - `line-length = 100`
  - `target-version = "py312"`
  - module-specific `src = [...]`
  - `[tool.ruff.lint]`
  - `select = ["E", "F", "I", "UP", "S"]`
  - `ignore = ["E501"]`
  - `[tool.ruff.lint.isort]`
  - module-specific `known-first-party = [...]`
- Module-local quality/security commands should be available and kept passing:
  - `python -m ruff check <module paths>`
  - `python -m pylint <module paths>`
  - `python -m pytest -q -s`
- Ruff issues should be checked and addressed where possible as part of focused changes.
- Keep TOML metadata synchronized with repository automation in the same change:
  - when build, test, lint, security, packaging, or release automation adds or changes a Python
    tool, update the owning package's `pyproject.toml` dependency extras and `[tool.*]`
    configuration as applicable
  - when automation applies across multiple packaged modules, review every affected
    `pyproject.toml` rather than updating only the automation runner
  - update environment/bootstrap installers, metadata contract tests, and developer documentation
    so they install and describe the same extras and tool versions declared by the TOML files
  - remove obsolete TOML dependencies and configuration when the corresponding automation is
    removed
- If a module cannot store dev extras directly in `pyproject.toml`, keep the equivalent baseline in its actual metadata source of truth (for example `config-service/build_config.py`).

## UI Consistency Rules

- Keep browser UI implementation aligned across `config-service` and `provider`:
  - use modular vanilla JavaScript with namespace factories (`create(deps)` pattern).
  - separate concerns into state/bootstrap, behavior/functions, and bindings/event wiring.
  - prefer dependency injection between modules instead of implicit globals.
- Preferred frontend libraries:
  - prefer no external frontend frameworks (no React/Vue/Angular/Svelte) unless explicitly approved.
  - prefer platform/browser APIs and existing local helpers first.
  - keep UI assets as static JS/CSS/HTML served by Quart routes.
  - when a Python-served UI returns HTML, keep the page markup in external `.html` asset files and have Python only load/render placeholders; avoid large inline HTML strings in Python modules.
- Script/module shape for consistency:
  - expose module APIs on `window.<ModuleName>`.
  - if a UI has a framework bootstrap module, load scripts in this order:
    1. state
    2. functions/helpers
    3. framework/bootstrap
    4. bindings
- Styling consistency:
  - use shared CSS variables and existing class naming patterns in each UI.
  - avoid introducing one-off inline styles when a class-based style can be reused.
- Testing and change safety:
  - update or add endpoint/UI tests whenever UI asset routes or script references change.
  - validate JavaScript syntax (`node --check`) and run targeted UI/backend tests for changed UI paths.

## Configuration Consistency Rules

- For shared runtime configuration, prefer a common OpAMP JSON file with component settings nested under:
  - `opamp.<component_key>`
- Use stable snake_case component keys for new shared config objects unless an existing component already has an established key.
- Component code should read its values from the shared config object before falling back to component-local legacy JSON shapes.
- Environment variables must remain the highest-precedence override for runtime configuration.
- Recommended precedence for component-owned settings is:
  1. explicit function or CLI argument
  2. environment variable override
  3. shared OpAMP config JSON under `opamp.<component_key>`
  4. legacy component-local config shape, only when needed for backward compatibility
  5. code default
- Paths loaded from config JSON should support relative values and resolve them relative to the config file location.
- When a component exposes multiple related settings, group them in nested objects such as:
  - `storage`
  - `authorization`
  - `state_persistence`
- When adding a new config value, update the loader, env-var precedence, tests, and component documentation together.
- For `svr-credentials-mgr`, shared config now lives under:
  - `opamp.svr_credentials_manager`
- For `svr-credentials-mgr`, storage-related values such as mapping paths, plaintext credential paths, managed file directories, TLS option files, and keyring backend selection should be sourced from that shared config object when env vars are not set.

## Authentication Consistency Rules

- Do not add manual bearer-token entry controls to browser UIs just to reach protected APIs.
- UI authentication should come from a host-managed or deployment-managed authentication flow, for example:
  - an embedded host application
  - a reverse proxy or gateway
  - a browser/session-based login flow
  - an IdP-backed authentication boundary
- Keep server-side auth enforcement configurable even when the UI does not expose token entry.
- For `svr-credentials-mgr`, the credentials-manager API auth mode must follow this precedence order:
  1. `SVR_CREDENTIALS_UI_USE_AUTHORIZATION`
  2. `opamp.svr_credentials_manager.authorization.ui_use_authorization` in the shared config JSON
  3. embedded provider `ui_use_authorization`
- The credentials-manager config file must be able to switch auth off explicitly with:
  - `opamp.svr_credentials_manager.authorization.ui_use_authorization: "none"`
- Supported credentials-manager auth mode values remain:
  - `none`
  - `config-token`
  - `idp`
- When updating auth behavior, keep the UI, service config, environment-variable precedence, tests, and component documentation aligned.

## Security Check Guidelines

- Security checks are part of the build process and must be run before artifact packaging.
- Full-repo gate:
  - `python3 scripts/security_checks.py`
- Focused module changes should use the module-local baseline commands from `pyproject.toml`:
  - `python -m ruff check <module paths>`
  - `python -m pylint <module paths>`
  - `python -m pytest -q -s`
- Broad/refactor/release work should run the full-repo gate instead of only targeted module checks.
- When shared contracts change (`shared/`, top-level scripts, cross-component behavior), run the full-repo gate.
- Build scripts must run the full security gate before packaging artifacts.
