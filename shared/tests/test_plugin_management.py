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

"""Tests for the common package based plugin CLI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from shared import plugin_management

PLUGIN_GROUP = "opamp_consumer.plugins"
PROVIDER_PLUGIN_GROUP = "opamp_provider.plugins"
PROVIDER_COMMAND_GROUP = "opamp_provider.custom_commands"
PLUGIN_NAME = "example-plugin"
PLUGIN_SOURCE = "example_plugin"
REPORT_INSTALL_KEY = plugin_management.REPORT_INSTALL_KEY
REPORT_METADATA_KEY = plugin_management.REPORT_METADATA_KEY
REPORT_NAME_KEY = plugin_management.REPORT_NAME_KEY
REPORT_REQUESTED_KEY = plugin_management.REPORT_REQUESTED_KEY
REGISTRY_SOURCE_KEY = plugin_management.REGISTRY_SOURCE_KEY
REGISTRY_DISTRIBUTION_KEY = plugin_management.REGISTRY_DISTRIBUTION_KEY
REGISTRY_GROUP_KEY = plugin_management.REGISTRY_GROUP_KEY


def test_plugin_cli_arguments_are_mutually_exclusive() -> None:
    """Prevent a single command from installing and removing a plugin."""
    parser = argparse.ArgumentParser()
    plugin_management.add_plugin_cli_arguments(parser)
    assert parser.parse_args(["--register-plugin", PLUGIN_SOURCE]).register_plugin == PLUGIN_SOURCE
    with pytest.raises(SystemExit):
        parser.parse_args(
            ["--register-plugin", PLUGIN_SOURCE, "--unregister-plugin", PLUGIN_SOURCE]
        )


def test_register_and_unregister_plugin_folder(tmp_path: Path, monkeypatch) -> None:
    """Track one packaged source and uninstall only its reported distribution."""
    plugin_folder = tmp_path / PLUGIN_SOURCE
    plugin_folder.mkdir()
    (plugin_folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    registry_path = tmp_path / "registry.json"
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: registry_path)
    monkeypatch.setattr(plugin_management, "_ensure_pip", lambda: None)
    monkeypatch.chdir(tmp_path)
    commands: list[list[str]] = []

    def fake_run(command: list[str], *, check: bool) -> None:
        """Write pip's report and capture install/uninstall commands.

        Args:
            command: Python pip command to simulate.
            check: Whether pip errors would be raised.
        """
        assert check
        commands.append(command)
        if "--report" in command:
            report_path = Path(command[command.index("--report") + 1])
            report_path.write_text(
                json.dumps({
                    REPORT_INSTALL_KEY: [{
                        REPORT_REQUESTED_KEY: True,
                        REPORT_METADATA_KEY: {REPORT_NAME_KEY: PLUGIN_NAME},
                    }]
                }),
                encoding="utf-8",
            )

    monkeypatch.setattr(plugin_management.subprocess, "run", fake_run)
    monkeypatch.setattr(
        plugin_management.metadata,
        "distribution",
        lambda distribution_name: SimpleNamespace(
            entry_points=[SimpleNamespace(group=PLUGIN_GROUP)]
        ),
    )

    assert plugin_management.register_plugin(PLUGIN_SOURCE, entry_point_group=PLUGIN_GROUP) == PLUGIN_NAME
    assert json.loads(registry_path.read_text(encoding="utf-8")) == [
        {
            REGISTRY_SOURCE_KEY: str(plugin_folder),
            REGISTRY_DISTRIBUTION_KEY: PLUGIN_NAME,
            REGISTRY_GROUP_KEY: PLUGIN_GROUP,
        }
    ]
    assert commands[0][-1] == str(plugin_folder)
    assert plugin_management.unregister_plugin(PLUGIN_SOURCE, entry_point_group=PLUGIN_GROUP) == PLUGIN_NAME
    assert commands[1][-4:] == ["uninstall", "--yes", "--", PLUGIN_NAME]
    assert json.loads(registry_path.read_text(encoding="utf-8")) == []


def test_register_rejects_package_without_expected_entry_point(tmp_path: Path, monkeypatch) -> None:
    """Do not record a wheel unless its installed metadata exposes the component group."""
    plugin_wheel = tmp_path / "example_plugin-1.0-py3-none-any.whl"
    plugin_wheel.touch()
    registry_path = tmp_path / "registry.json"
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: registry_path)
    monkeypatch.setattr(plugin_management, "_ensure_pip", lambda: None)

    def fake_run(command: list[str], *, check: bool) -> None:
        """Supply the single requested distribution in pip's report.

        Args:
            command: Pip installation arguments.
            check: Whether pip should report failures.
        """
        assert check
        Path(command[command.index("--report") + 1]).write_text(
            json.dumps({
                REPORT_INSTALL_KEY: [{
                    REPORT_REQUESTED_KEY: True,
                    REPORT_METADATA_KEY: {REPORT_NAME_KEY: PLUGIN_NAME},
                }]
            }),
            encoding="utf-8",
        )

    monkeypatch.setattr(plugin_management.subprocess, "run", fake_run)
    monkeypatch.setattr(
        plugin_management.metadata,
        "distribution",
        lambda distribution_name: SimpleNamespace(entry_points=[]),
    )

    with pytest.raises(ValueError, match="has no entry point"):
        plugin_management.register_plugin(str(plugin_wheel), entry_point_group=PLUGIN_GROUP)
    assert not registry_path.exists()


def test_register_accepts_secondary_provider_plugin_group(tmp_path: Path, monkeypatch) -> None:
    """Accept provider command packages through the same plugin CLI."""
    plugin_folder = tmp_path / PLUGIN_SOURCE
    plugin_folder.mkdir()
    (plugin_folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: tmp_path / "registry.json")
    monkeypatch.setattr(plugin_management, "_ensure_pip", lambda: None)

    def fake_run(command: list[str], *, check: bool) -> None:
        """Provide pip's requested distribution report.

        Args:
            command: Pip installation arguments.
            check: Whether pip should report failures.
        """
        assert check
        Path(command[command.index("--report") + 1]).write_text(
            json.dumps({
                REPORT_INSTALL_KEY: [{
                    REPORT_REQUESTED_KEY: True,
                    REPORT_METADATA_KEY: {REPORT_NAME_KEY: PLUGIN_NAME},
                }]
            }),
            encoding="utf-8",
        )

    monkeypatch.setattr(plugin_management.subprocess, "run", fake_run)
    monkeypatch.setattr(
        plugin_management.metadata,
        "distribution",
        lambda distribution_name: SimpleNamespace(
            entry_points=[SimpleNamespace(group=PROVIDER_COMMAND_GROUP)]
        ),
    )
    assert plugin_management.register_plugin(
        str(plugin_folder),
        entry_point_group=PROVIDER_PLUGIN_GROUP,
        additional_entry_point_groups=(PROVIDER_COMMAND_GROUP,),
    ) == PLUGIN_NAME


def test_unregister_rejects_untracked_source(tmp_path: Path, monkeypatch) -> None:
    """Avoid uninstalling an unrelated package from an arbitrary source string."""
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: tmp_path / "registry.json")
    with pytest.raises(ValueError, match="is not registered"):
        plugin_management.unregister_plugin(PLUGIN_SOURCE, entry_point_group=PLUGIN_GROUP)


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("https://example.org/plugin.zip", "must point to a wheel"),
        ("https://user:pass@example.org/plugin.whl", "must not contain credentials"),  # pragma: allowlist secret
        ("ftp://example.org/plugin.whl", "local path or HTTP"),
        ("missing.whl", "packaged folder or wheel"),
    ],
)
def test_register_rejects_invalid_sources(source: str, message: str) -> None:
    """Reject unsupported or missing plugin artifacts before invoking pip.

    Args:
        source: Invalid package source to validate.
        message: Expected reason for rejection.
    """
    with pytest.raises(ValueError, match=message):
        plugin_management.register_plugin(source, entry_point_group=PLUGIN_GROUP)


def test_register_rejects_folder_without_packaging_metadata(tmp_path: Path) -> None:
    """Require installable Python source rather than an arbitrary code folder."""
    plugin_folder = tmp_path / PLUGIN_SOURCE
    plugin_folder.mkdir()
    with pytest.raises(ValueError, match="packaging metadata"):
        plugin_management.register_plugin(str(plugin_folder), entry_point_group=PLUGIN_GROUP)


def test_ensure_pip_bootstraps_only_when_missing(monkeypatch) -> None:
    """Support uv environments that omit pip without reinstalling it when present."""
    commands: list[list[str]] = []
    monkeypatch.setattr(plugin_management.importlib.util, "find_spec", lambda module: None)
    monkeypatch.setattr(
        plugin_management.subprocess,
        "run",
        lambda command, *, check: commands.append(command),
    )
    plugin_management._ensure_pip()
    assert commands[0][-3:] == ["-m", "ensurepip", "--default-pip"]
    monkeypatch.setattr(plugin_management.importlib.util, "find_spec", lambda module: object())
    plugin_management._ensure_pip()
    assert len(commands) == 1


def test_registry_rejects_invalid_payload(tmp_path: Path, monkeypatch) -> None:
    """Avoid removing packages when the environment registry is malformed."""
    registry_path = tmp_path / "registry.json"
    registry_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: registry_path)
    with pytest.raises(ValueError, match="invalid plugin registry"):
        plugin_management.unregister_plugin(PLUGIN_SOURCE, entry_point_group=PLUGIN_GROUP)


def test_registered_source_cannot_be_added_twice(tmp_path: Path, monkeypatch) -> None:
    """Avoid rerunning pip for a source already tracked for the component."""
    plugin_folder = tmp_path / PLUGIN_SOURCE
    plugin_folder.mkdir()
    (plugin_folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps([{
            REGISTRY_SOURCE_KEY: str(plugin_folder),
            REGISTRY_DISTRIBUTION_KEY: PLUGIN_NAME,
            REGISTRY_GROUP_KEY: PLUGIN_GROUP,
        }]),
        encoding="utf-8",
    )
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: registry_path)
    with pytest.raises(ValueError, match="already registered"):
        plugin_management.register_plugin(str(plugin_folder), entry_point_group=PLUGIN_GROUP)


def test_unregister_removes_distribution_used_by_another_component(
    tmp_path: Path, monkeypatch
) -> None:
    """Remove every registration when pip uninstalls a shared package."""
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps(
            [
                {
                    REGISTRY_SOURCE_KEY: str(tmp_path),
                    REGISTRY_DISTRIBUTION_KEY: PLUGIN_NAME,
                    REGISTRY_GROUP_KEY: PLUGIN_GROUP,
                },
                {
                    REGISTRY_SOURCE_KEY: str(tmp_path),
                    REGISTRY_DISTRIBUTION_KEY: PLUGIN_NAME,
                    REGISTRY_GROUP_KEY: PROVIDER_PLUGIN_GROUP,
                },
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: registry_path)
    monkeypatch.setattr(plugin_management, "_ensure_pip", lambda: None)
    commands: list[list[str]] = []
    monkeypatch.setattr(
        plugin_management.subprocess,
        "run",
        lambda command, *, check: commands.append(command),
    )
    assert plugin_management.unregister_plugin(str(tmp_path), entry_point_group=PLUGIN_GROUP) == PLUGIN_NAME
    assert commands[0][-1] == PLUGIN_NAME
    assert json.loads(registry_path.read_text(encoding="utf-8")) == []


def test_cli_unregistration_stops_runtime_startup(monkeypatch) -> None:
    """Dispatch the unregistration option to the shared helper."""
    monkeypatch.setattr(
        plugin_management,
        "unregister_plugin",
        lambda source, *, entry_point_group: PLUGIN_NAME,
    )
    assert plugin_management.run_plugin_cli_action(
        argparse.Namespace(unregister_plugin=PLUGIN_SOURCE), entry_point_group=PLUGIN_GROUP
    )


@pytest.mark.parametrize(
    ("report_install", "message"),
    [
        ([], "exactly one requested"),
        ([{
            REPORT_REQUESTED_KEY: True,
            REPORT_METADATA_KEY: {REPORT_NAME_KEY: "-bad"},
        }], "invalid plugin distribution name"),
    ],
)
def test_register_rejects_unusable_pip_reports(
    tmp_path: Path, monkeypatch, report_install: list[dict], message: str
) -> None:
    """Avoid recording packages pip cannot identify as one valid plugin.

    Args:
        tmp_path: Temporary package and registry location.
        monkeypatch: Fixture replacing pip process calls.
        report_install: Install records to include in the fake pip report.
        message: Expected validation error.
    """
    plugin_folder = tmp_path / PLUGIN_SOURCE
    plugin_folder.mkdir()
    (plugin_folder / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: tmp_path / "registry.json")
    monkeypatch.setattr(plugin_management, "_ensure_pip", lambda: None)

    def fake_run(command: list[str], *, check: bool) -> None:
        """Write a pip report with the requested install records.

        Args:
            command: Pip command containing the report path.
            check: Whether pip errors should be raised.
        """
        assert check
        Path(command[command.index("--report") + 1]).write_text(
            json.dumps({REPORT_INSTALL_KEY: report_install}), encoding="utf-8"
        )

    monkeypatch.setattr(plugin_management.subprocess, "run", fake_run)
    with pytest.raises(ValueError, match=message):
        plugin_management.register_plugin(str(plugin_folder), entry_point_group=PLUGIN_GROUP)


def test_register_reinstalls_wheel_already_present(tmp_path: Path, monkeypatch) -> None:
    """Record an existing wheel when pip's first report has no new install."""
    plugin_wheel = tmp_path / "example_plugin-1.0-py3-none-any.whl"
    plugin_wheel.touch()
    monkeypatch.setattr(plugin_management, "_registry_path", lambda: tmp_path / "registry.json")
    monkeypatch.setattr(plugin_management, "_ensure_pip", lambda: None)
    commands: list[list[str]] = []

    def fake_run(command: list[str], *, check: bool) -> None:
        """Return an empty first report and one requested reinstall.

        Args:
            command: Pip command containing the report path.
            check: Whether pip errors should be raised.
        """
        assert check
        commands.append(command)
        installed = []
        if "--force-reinstall" in command:
            installed = [{
                REPORT_REQUESTED_KEY: True,
                REPORT_METADATA_KEY: {REPORT_NAME_KEY: PLUGIN_NAME},
            }]
        Path(command[command.index("--report") + 1]).write_text(
            json.dumps({REPORT_INSTALL_KEY: installed}), encoding="utf-8"
        )

    monkeypatch.setattr(plugin_management.subprocess, "run", fake_run)
    monkeypatch.setattr(
        plugin_management.metadata,
        "distribution",
        lambda distribution_name: SimpleNamespace(
            entry_points=[SimpleNamespace(group=PLUGIN_GROUP)]
        ),
    )
    assert plugin_management.register_plugin(str(plugin_wheel), entry_point_group=PLUGIN_GROUP) == PLUGIN_NAME
    assert len(commands) == 2
    assert "--no-deps" in commands[1]


def test_wheel_url_accepts_query_without_storing_it() -> None:
    """Use the full URL for pip while keeping URL query data out of the registry key."""
    source_url = "https://example.org/example_plugin-1.0-py3-none-any.whl?token=example"
    source_key, install_source = plugin_management._normalize_source(
        source_url, require_exists=True
    )
    assert source_key == "https://example.org/example_plugin-1.0-py3-none-any.whl"
    assert install_source == source_url


def test_run_plugin_cli_action_skips_startup_only_when_requested(monkeypatch) -> None:
    """Return whether an action was selected without needing the runtime config."""
    monkeypatch.setattr(
        plugin_management,
        "register_plugin",
        lambda source, *, entry_point_group, additional_entry_point_groups: PLUGIN_NAME,
    )
    assert not plugin_management.run_plugin_cli_action(
        argparse.Namespace(), entry_point_group=PLUGIN_GROUP
    )
    assert plugin_management.run_plugin_cli_action(
        argparse.Namespace(register_plugin=PLUGIN_SOURCE), entry_point_group=PLUGIN_GROUP
    )
