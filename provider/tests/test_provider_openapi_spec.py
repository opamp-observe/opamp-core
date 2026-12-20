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

"""Check the published provider OpenAPI contract against live provider routes."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft4Validator

from opamp_provider.app import app
from opamp_provider.mcptool.routes import _tool_openapi_spec_payload

SPEC_PATH = Path(__file__).resolve().parents[2] / "docs" / "provider_openapi.json"
HTTP_METHODS = frozenset({"get", "post", "put", "delete"})
MANAGEMENT_PREFIX = "/api/"
TOOL_PREFIX = "/tool"
METRICS_PATH = "/metrics"
SEMVER_PATTERN = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?\Z")
SCHEMA_REFERENCE_PREFIX = "#/components/schemas/"
OPENAPI_VERSION = "3.0.3"
INFO_KEY = "info"
VERSION_KEY = "version"
PATHS_KEY = "paths"
COMPONENTS_KEY = "components"
SCHEMAS_KEY = "schemas"
REFERENCE_KEY = "$ref"


def _load_spec() -> dict[str, Any]:
    """Read the versioned provider contract from the documentation tree."""
    return json.loads(SPEC_PATH.read_text(encoding="utf-8"))


def _live_http_operations() -> set[tuple[str, str]]:
    """Enumerate provider-owned HTTP operations from the running Quart route map."""
    operations: set[tuple[str, str]] = set()
    for rule in app.url_map.iter_rules():
        path = rule.rule.replace("<client_id>", "{client_id}")
        if not (
            path.startswith(MANAGEMENT_PREFIX)
            or path.startswith(TOOL_PREFIX)
            or path == METRICS_PATH
        ):
            continue
        operations.update(
            (path, method.lower())
            for method in rule.methods or ()
            if method.lower() in HTTP_METHODS
        )
    return operations


def _schema_references(value: Any) -> set[str]:
    """Collect local schema references from nested OpenAPI mappings and lists.

    Args:
        value: Any nested part of the OpenAPI document.
    """
    if isinstance(value, dict):
        references = {value[REFERENCE_KEY]} if REFERENCE_KEY in value else set()
        for nested_value in value.values():
            references.update(_schema_references(nested_value))
        return references
    if isinstance(value, list):
        references: set[str] = set()
        for nested_value in value:
            references.update(_schema_references(nested_value))
        return references
    return set()


def test_spec_covers_every_provider_management_and_tool_route() -> None:
    """Make additions and removals of provider endpoints update the API contract."""
    spec = _load_spec()
    documented = {
        (path, method)
        for path, path_item in spec[PATHS_KEY].items()
        for method in path_item
        if method in HTTP_METHODS
    }
    assert documented == _live_http_operations()


def test_spec_has_semver_and_resolvable_schemas() -> None:
    """Keep the specification parseable and references usable by client generators."""
    spec = _load_spec()
    assert spec["openapi"] == OPENAPI_VERSION
    assert SEMVER_PATTERN.fullmatch(spec[INFO_KEY][VERSION_KEY])
    schemas = spec[COMPONENTS_KEY][SCHEMAS_KEY]
    for schema in schemas.values():
        Draft4Validator.check_schema(schema)
    for path_item in spec[PATHS_KEY].values():
        for operation in path_item.values():
            for response in operation["responses"].values():
                for media_type in response.get("content", {}).values():
                    Draft4Validator.check_schema(media_type["schema"])
            for media_type in operation.get("requestBody", {}).get("content", {}).values():
                Draft4Validator.check_schema(media_type["schema"])
    references = _schema_references(spec)
    assert references
    assert all(reference.startswith(SCHEMA_REFERENCE_PREFIX) for reference in references)
    assert all(
        reference.removeprefix(SCHEMA_REFERENCE_PREFIX) in schemas
        for reference in references
    )


def test_tool_contract_is_included_without_drift() -> None:
    """Keep the existing /tool specification synchronized with the full API."""
    spec = _load_spec()
    tool_spec = _tool_openapi_spec_payload()
    assert spec[INFO_KEY][VERSION_KEY] == tool_spec[INFO_KEY][VERSION_KEY]
    assert spec[COMPONENTS_KEY]["securitySchemes"] == tool_spec[COMPONENTS_KEY]["securitySchemes"]
    for path, path_item in tool_spec[PATHS_KEY].items():
        assert spec[PATHS_KEY][path] == path_item
    for schema_name, schema in tool_spec[COMPONENTS_KEY][SCHEMAS_KEY].items():
        assert spec[COMPONENTS_KEY][SCHEMAS_KEY][schema_name] == schema


def test_management_operations_explain_requests_and_responses() -> None:
    """Require useful input/output descriptions for third-party UI developers."""
    spec = _load_spec()
    operation_ids: set[str] = set()
    for path, path_item in spec[PATHS_KEY].items():
        if not path.startswith(MANAGEMENT_PREFIX) and path != METRICS_PATH:
            continue
        for method, operation in path_item.items():
            assert operation["summary"]
            assert operation["description"]
            operation_id = operation["operationId"]
            assert operation_id not in operation_ids
            operation_ids.add(operation_id)
            assert any(status.startswith("2") for status in operation["responses"])
            if method in {"post", "put"} and path not in {
                "/api/clients/{client_id}/identify", "/api/settings/state/save"
            }:
                assert "application/json" in operation["requestBody"]["content"]


@pytest.mark.asyncio
async def test_documented_client_and_settings_responses_match_live_shapes() -> None:
    """Check representative read response fields against the running provider."""
    spec = _load_spec()
    async with app.test_client() as client:
        clients_response = await client.get("/api/clients")
        settings_response = await client.get("/api/settings/comms")
        commands_response = await client.get("/tool/commands")
    assert clients_response.status_code == 200
    assert settings_response.status_code == 200
    assert commands_response.status_code == 200
    clients = await clients_response.get_json()
    settings = await settings_response.get_json()
    commands = await commands_response.get_json()
    schemas = spec[COMPONENTS_KEY][SCHEMAS_KEY]
    assert set(schemas["ApiClientList"]["required"]) <= set(clients)
    assert set(schemas["CommsSettings"]["required"]) <= set(settings)
    assert set(schemas["CommandList"]["required"]) <= set(commands)
    assert all(
        set(schemas["CommandMetadata"]["required"]) <= set(command)
        for command in commands["commands"]
    )
