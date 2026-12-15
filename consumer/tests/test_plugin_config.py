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

"""Tests for shared consumer plugin configuration helpers."""

# ruff: noqa: S101

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from opamp_consumer import plugin_config
from opamp_consumer.plugin_config import (
    ConsumerPluginConfigContext,
    collect_consumer_plugin_config_updates,
    looks_like_executable_path,
    resolve_optional_executable_from_config,
)

BARE_COMMAND = "agent"
BARE_COMMAND_WITH_EXTENSION = "agent.exe"
EMPTY_COMMAND = ""
POSIX_RELATIVE_EXECUTABLE_PATH = "bin/agent"
DOT_RELATIVE_EXECUTABLE_PATH = "./agent"
USER_RELATIVE_EXECUTABLE_PATH = "~/bin/agent"
WINDOWS_DRIVE_RELATIVE_EXECUTABLE_PATH = "C:agent.exe"
WINDOWS_ABSOLUTE_EXECUTABLE_PATH = "C:\\tools\\agent.exe"
EXPECTED_RELATIVE_EXECUTABLE_PATH = "bin/agent"
EXPECTED_WINDOWS_ABSOLUTE_EXECUTABLE_PATH = "C:\\tools\\agent.exe"
AGENT_BASE_ENV_NAME = "OPAMP_AGENT_BASE_PATH"
WINDOWS_AGENT_BASE_ENV_NAME = "OPAMP_WINDOWS_AGENT_BASE_PATH"
CFG_EXECUTABLE_PATH = "executable_path"
PLUGIN_IMPORT_ERROR_MESSAGE = (
    "cannot import name 'KEY_HEALTH' from partially initialized module "
    "'opamp_consumer.abstract_client'"
)


@pytest.mark.parametrize(
    ("raw_value", "expected"),
    [
        (EMPTY_COMMAND, False),
        (BARE_COMMAND, False),
        (BARE_COMMAND_WITH_EXTENSION, False),
        (POSIX_RELATIVE_EXECUTABLE_PATH, True),
        (DOT_RELATIVE_EXECUTABLE_PATH, True),
        (USER_RELATIVE_EXECUTABLE_PATH, True),
        (WINDOWS_DRIVE_RELATIVE_EXECUTABLE_PATH, True),
        (WINDOWS_ABSOLUTE_EXECUTABLE_PATH, True),
    ],
)
def test_looks_like_executable_path_classifies_commands_and_paths(
    raw_value: str,
    expected: bool,
) -> None:
    """Executable helper should distinguish PATH commands from filesystem paths.

    Args:
        raw_value: Configured executable value supplied by a plugin.
        expected: Expected path-like classification result.
    """
    assert looks_like_executable_path(raw_value) is expected


def test_resolve_optional_executable_from_config_keeps_bare_commands(
    tmp_path: Path,
) -> None:
    """Bare executable commands should stay unchanged for PATH lookup.

    Args:
        tmp_path: Pytest temporary directory fixture for the owning config file.
    """
    config_path = tmp_path / "opamp.json"

    resolved = resolve_optional_executable_from_config(
        raw_value=BARE_COMMAND,
        config_path=config_path,
    )

    assert resolved == BARE_COMMAND


def test_resolve_optional_executable_from_config_resolves_relative_paths(
    tmp_path: Path,
) -> None:
    """Relative executable paths should resolve beside the owning config file.

    Args:
        tmp_path: Pytest temporary directory fixture for the owning config file.
    """
    config_path = tmp_path / "opamp.json"

    resolved = resolve_optional_executable_from_config(
        raw_value=POSIX_RELATIVE_EXECUTABLE_PATH,
        config_path=config_path,
    )

    assert resolved == str((tmp_path / EXPECTED_RELATIVE_EXECUTABLE_PATH).resolve())


def test_resolve_optional_executable_from_config_preserves_windows_absolute_paths(
    tmp_path: Path,
) -> None:
    """Windows absolute paths should be preserved even on non-Windows test hosts.

    Args:
        tmp_path: Pytest temporary directory fixture for the owning config file.
    """
    config_path = tmp_path / "opamp.json"

    resolved = resolve_optional_executable_from_config(
        raw_value=WINDOWS_ABSOLUTE_EXECUTABLE_PATH,
        config_path=config_path,
    )

    assert resolved == EXPECTED_WINDOWS_ABSOLUTE_EXECUTABLE_PATH


def test_resolve_optional_executable_from_config_omits_blank_values(
    tmp_path: Path,
) -> None:
    """Blank executable settings should remain absent from plugin updates.

    Args:
        tmp_path: Pytest temporary directory fixture for the owning config file.
    """
    config_path = tmp_path / "opamp.json"

    resolved = resolve_optional_executable_from_config(
        raw_value=EMPTY_COMMAND,
        config_path=config_path,
    )

    assert resolved is None


def test_resolve_optional_executable_from_config_expands_braced_base_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Expand a shared base directory before resolving an agent executable.

    Args:
        monkeypatch: Pytest fixture for the base directory environment variable.
        tmp_path: Pytest temporary directory containing the executable path.
    """
    monkeypatch.setenv(AGENT_BASE_ENV_NAME, str(tmp_path))

    resolved = resolve_optional_executable_from_config(
        raw_value=f"${{{AGENT_BASE_ENV_NAME}}}/vector/bin/vector",
        config_path=tmp_path / "consumer" / "opamp.json",
    )

    assert resolved == str(tmp_path / "vector" / "bin" / "vector")


def test_resolve_optional_executable_from_config_expands_percent_base_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Expand Windows percent references even when tests run on another OS.

    Args:
        monkeypatch: Pytest fixture for the base directory environment variable.
        tmp_path: Pytest temporary directory containing the owning config file.
    """
    monkeypatch.setenv(WINDOWS_AGENT_BASE_ENV_NAME, r"D:\dev-tools")

    resolved = resolve_optional_executable_from_config(
        raw_value=f"%{WINDOWS_AGENT_BASE_ENV_NAME}%\\vector\\bin\\vector.exe",
        config_path=tmp_path / "opamp.json",
    )

    assert resolved == r"D:\dev-tools\vector\bin\vector.exe"


def test_resolve_optional_executable_from_config_rejects_missing_base_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Report an unset base variable instead of launching a literal placeholder.

    Args:
        monkeypatch: Pytest fixture ensuring the variable is absent.
        tmp_path: Pytest temporary directory containing the owning config file.
    """
    monkeypatch.delenv(AGENT_BASE_ENV_NAME, raising=False)

    with pytest.raises(ValueError, match=AGENT_BASE_ENV_NAME):
        resolve_optional_executable_from_config(
            raw_value=f"${{{AGENT_BASE_ENV_NAME}}}/vector/bin/vector",
            config_path=tmp_path / "opamp.json",
        )


@pytest.mark.parametrize(
    ("module_name", "service_type", "resolved_attribute"),
    [
        ("opamp_consumer.fluentbit.client", "fluentbit", "agent_executable_path"),
        ("opamp_consumer.fluentd.client", "fluentd", "agent_executable_path"),
        ("opamp_consumer.vector.client", "vector", "vector_executable_path"),
        (
            "opamp_consumer.elastic_agent.client",
            "elastic_agent",
            "elastic_agent_executable_path",
        ),
        (
            "opamp_consumer.elastic_heartbeat.client",
            "elastic_heartbeat",
            "elastic_heartbeat_executable_path",
        ),
    ],
)
def test_agent_plugin_executable_paths_use_shared_base_environment(
    module_name: str,
    service_type: str,
    resolved_attribute: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Resolve each specialized plugin's executable against one environment base.

    Args:
        module_name: Built-in plugin module containing its config hook.
        service_type: Plugin identifier used in the config context.
        resolved_attribute: Result field containing the executable path.
        monkeypatch: Pytest fixture for the shared base environment variable.
        tmp_path: Pytest directory used as the agent base and config location.
    """
    monkeypatch.setenv(AGENT_BASE_ENV_NAME, str(tmp_path))
    plugin_module = importlib.import_module(module_name)
    context = ConsumerPluginConfigContext(
        service_type=service_type,
        section_name=service_type,
        raw_section={
            CFG_EXECUTABLE_PATH: f"${{{AGENT_BASE_ENV_NAME}}}/{service_type}/bin/agent"
        },
        consumer_raw={},
        config_path=tmp_path / "opamp.json",
    )

    updates = plugin_module.process_consumer_config(context)

    assert updates[resolved_attribute] == str(tmp_path / service_type / "bin" / "agent")


@pytest.mark.parametrize(
    ("module_name", "service_type", "environment_variable"),
    [
        (
            "opamp_consumer.fluentbit.client",
            "fluentbit",
            "OPAMP_FLUENTBIT_EXECUTABLE_PATH",
        ),
        (
            "opamp_consumer.fluentd.client",
            "fluentd",
            "OPAMP_FLUENTD_EXECUTABLE_PATH",
        ),
    ],
)
def test_shared_supervisor_plugin_executable_environment_precedence(
    module_name: str,
    service_type: str,
    environment_variable: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Prefer plugin env, then generic env, over a plugin JSON path.

    Args:
        module_name: Fluent Bit or Fluentd plugin module.
        service_type: Plugin key in the consumer config.
        environment_variable: Plugin-specific executable override name.
        monkeypatch: Pytest fixture for executable environment overrides.
        tmp_path: Pytest temporary directory containing the config file.
    """
    plugin_module = importlib.import_module(module_name)
    context = ConsumerPluginConfigContext(
        service_type=service_type,
        section_name=service_type,
        raw_section={CFG_EXECUTABLE_PATH: "plugin-config-agent"},
        consumer_raw={},
        config_path=tmp_path / "opamp.json",
    )
    monkeypatch.setenv(plugin_config.ENV_AGENT_EXECUTABLE_PATH, "generic-env-agent")

    assert plugin_module.process_consumer_config(context) == {}

    monkeypatch.setenv(environment_variable, "plugin-env-agent")

    assert plugin_module.process_consumer_config(context) == {
        plugin_config.CFG_AGENT_EXECUTABLE_PATH: "plugin-env-agent"
    }


def test_collect_consumer_plugin_config_updates_skips_partial_import(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Plugin hook discovery should not fail while abstract_client is importing.

    Args:
        monkeypatch: Pytest fixture used to simulate the circular import window.
        tmp_path: Pytest temporary directory fixture for the owning config file.
    """

    def fake_import_module(module_name: str) -> object:
        """Raise the same partial-import error produced by plugin client imports."""
        raise ImportError(PLUGIN_IMPORT_ERROR_MESSAGE)

    monkeypatch.setattr(plugin_config.importlib, "import_module", fake_import_module)

    updates = collect_consumer_plugin_config_updates(
        service_type="fluentbit",
        consumer_plugins=[],
        consumer_raw={},
        config_path=tmp_path / "opamp.json",
    )

    assert updates == {}
