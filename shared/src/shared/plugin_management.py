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

"""Install and remove packaged OpAMP plugins in the active Python environment."""

from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import pathlib
import re
import subprocess
import sys
import tempfile
from importlib import metadata
from urllib.parse import urlsplit, urlunsplit

LOGGER = logging.getLogger(__name__)
REGISTER_OPTION = "--register-plugin"
UNREGISTER_OPTION = "--unregister-plugin"
REGISTRY_FILENAME = "opamp-plugin-registry.json"
REPORT_INSTALL_KEY = "install"
REPORT_METADATA_KEY = "metadata"
REPORT_NAME_KEY = "name"
REPORT_REQUESTED_KEY = "requested"
REGISTRY_SOURCE_KEY = "source"
REGISTRY_DISTRIBUTION_KEY = "distribution"
REGISTRY_GROUP_KEY = "group"
PIP_MODULE = "pip"
WHEEL_SUFFIX = ".whl"
PROJECT_METADATA_FILENAMES = ("pyproject.toml", "setup.py", "setup.cfg")
HTTP_SCHEMES = frozenset({"http", "https"})
DISTRIBUTION_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")


def add_plugin_cli_arguments(parser: argparse.ArgumentParser) -> None:
    """Add mutually exclusive plugin actions to a component parser.

    Args:
        parser: Parser used by the provider or consumer command.
    """
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(REGISTER_OPTION, metavar="SOURCE", help="install a plugin folder or wheel")
    actions.add_argument(UNREGISTER_OPTION, metavar="SOURCE", help="remove a registered plugin")


def _normalize_source(source: str, *, require_exists: bool) -> tuple[str, str]:
    """Return a stable registry key and install argument for a folder, wheel, or URL.

    Args:
        source: User supplied path or wheel URL.
        require_exists: Whether registration must find a local artifact now.
    """
    parsed_url = urlsplit(source)
    if parsed_url.scheme in HTTP_SCHEMES and parsed_url.netloc:
        if not parsed_url.path.lower().endswith(WHEEL_SUFFIX):
            raise ValueError("plugin URL must point to a wheel")
        if parsed_url.username or parsed_url.password:
            raise ValueError("plugin URL must not contain credentials")
        return urlunsplit((parsed_url.scheme, parsed_url.netloc, parsed_url.path, "", "")), source
    if parsed_url.scheme and parsed_url.scheme not in HTTP_SCHEMES and "://" in source:
        raise ValueError("plugin source must be a local path or HTTP(S) wheel URL")
    source_path = pathlib.Path(source).expanduser().resolve()
    if require_exists:
        if source_path.is_dir():
            has_metadata = any(
                (source_path / filename).is_file() for filename in PROJECT_METADATA_FILENAMES
            )
            if not has_metadata:
                raise ValueError("plugin folder must contain Python packaging metadata")
        elif not source_path.is_file() or source_path.suffix.lower() != WHEEL_SUFFIX:
            raise ValueError("plugin source must be a packaged folder or wheel")
    return str(source_path), str(source_path)


def _registry_path() -> pathlib.Path:
    """Return the registry file belonging to the active Python environment."""
    return pathlib.Path(sys.prefix) / REGISTRY_FILENAME


def _ensure_pip() -> None:
    """Bootstrap pip when a uv-created environment does not include it."""
    if importlib.util.find_spec(PIP_MODULE) is None:
        subprocess.run(  # noqa: S603 - fixed Python/ensurepip command.
            [sys.executable, "-m", "ensurepip", "--default-pip"], check=True
        )


def _read_registry() -> list[dict[str, str]]:
    """Load registrations written by this CLI, rejecting invalid registry data."""
    registry_path = _registry_path()
    if not registry_path.exists():
        return []
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        raise ValueError(f"invalid plugin registry: {registry_path}")
    return payload


def _write_registry(registrations: list[dict[str, str]]) -> None:
    """Replace the environment registry after a successful pip operation.

    Args:
        registrations: Current source, distribution, and entry point group records.
    """
    registry_path = _registry_path()
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=registry_path.parent, delete=False
    ) as registry_file:
        json.dump(registrations, registry_file, indent=2, sort_keys=True)
        registry_file.write("\n")
        temporary_path = pathlib.Path(registry_file.name)
    temporary_path.replace(registry_path)


def register_plugin(
    source: str,
    *,
    entry_point_group: str,
    additional_entry_point_groups: tuple[str, ...] = (),
) -> str:
    """Install a plugin and record its distribution after checking its entry points.

    Args:
        source: Relative or absolute package folder, wheel, or HTTP(S) wheel URL.
        entry_point_group: Group that the host component loads at startup.
        additional_entry_point_groups: Other plugin groups accepted by the host.

    Returns:
        Installed distribution name.
    """
    source_key, install_source = _normalize_source(source, require_exists=True)
    registrations = _read_registry()
    if any(
        item.get(REGISTRY_SOURCE_KEY) == source_key
        and item.get(REGISTRY_GROUP_KEY) == entry_point_group
        for item in registrations
    ):
        raise ValueError("plugin source is already registered for this component")
    _ensure_pip()
    with tempfile.TemporaryDirectory() as report_directory:
        report_path = pathlib.Path(report_directory) / "pip-report.json"
        install_command = [
            sys.executable, "-m", PIP_MODULE, "install", "--report", str(report_path),
            install_source,
        ]
        subprocess.run(  # noqa: S603 - fixed Python/pip command; source is validated.
            install_command,
            check=True,
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not report.get(REPORT_INSTALL_KEY):
            reinstall_command = [
                sys.executable, "-m", PIP_MODULE, "install", "--force-reinstall", "--no-deps",
                "--report", str(report_path), install_source,
            ]
            subprocess.run(  # noqa: S603 - fixed Python/pip command; source is validated.
                reinstall_command, check=True
            )
            report = json.loads(report_path.read_text(encoding="utf-8"))
    installed = report.get(REPORT_INSTALL_KEY, [])
    requested = [item for item in installed if item.get(REPORT_REQUESTED_KEY)]
    if len(requested) != 1:
        raise ValueError("pip did not report exactly one requested plugin distribution")
    distribution_name = requested[0][REPORT_METADATA_KEY][REPORT_NAME_KEY]
    valid_name = (
        isinstance(distribution_name, str)
        and DISTRIBUTION_NAME_PATTERN.fullmatch(distribution_name)
    )
    if not valid_name:
        raise ValueError("pip reported an invalid plugin distribution name")
    distribution = metadata.distribution(distribution_name)
    accepted_groups = (entry_point_group, *additional_entry_point_groups)
    if not any(point.group in accepted_groups for point in distribution.entry_points):
        raise ValueError(
            f"{distribution_name} has no entry point in {accepted_groups}; "
            "package was installed but cannot be registered"
        )
    registrations.append(
        {
            REGISTRY_SOURCE_KEY: source_key,
            REGISTRY_DISTRIBUTION_KEY: distribution_name,
            REGISTRY_GROUP_KEY: entry_point_group,
        }
    )
    _write_registry(registrations)
    LOGGER.debug("registered plugin distribution=%s group=%s", distribution_name, entry_point_group)
    return distribution_name


def unregister_plugin(source: str, *, entry_point_group: str) -> str:
    """Uninstall a previously registered plugin using its original source.

    Args:
        source: Original folder, wheel, or URL supplied during registration.
        entry_point_group: Group selected by the host component.

    Returns:
        Removed distribution name.
    """
    source_key, _install_source = _normalize_source(source, require_exists=False)
    registrations = _read_registry()
    matching = [
        item for item in registrations
        if item.get(REGISTRY_SOURCE_KEY) == source_key
        and item.get(REGISTRY_GROUP_KEY) == entry_point_group
    ]
    if not matching:
        raise ValueError("plugin source is not registered for this component")
    distribution_name = matching[0][REGISTRY_DISTRIBUTION_KEY]
    _ensure_pip()
    subprocess.run(  # noqa: S603 - fixed Python/pip command; name is validated on registration.
        [sys.executable, "-m", PIP_MODULE, "uninstall", "--yes", "--", distribution_name],
        check=True,
    )
    _write_registry(
        [
            item for item in registrations
            if item.get(REGISTRY_DISTRIBUTION_KEY) != distribution_name
        ]
    )
    LOGGER.debug(
        "unregistered plugin distribution=%s group=%s", distribution_name, entry_point_group
    )
    return distribution_name


def run_plugin_cli_action(
    args: argparse.Namespace,
    *,
    entry_point_group: str,
    additional_entry_point_groups: tuple[str, ...] = (),
) -> bool:
    """Run a requested plugin action and report whether normal startup should stop.

    Args:
        args: Parsed component command arguments.
        entry_point_group: Host specific Python entry point group.
        additional_entry_point_groups: Other plugin groups accepted by the host.
    """
    registration_source = getattr(args, "register_plugin", None)
    unregistration_source = getattr(args, "unregister_plugin", None)
    if registration_source or unregistration_source:
        logging.basicConfig(level=logging.DEBUG)
        LOGGER.setLevel(logging.DEBUG)
    if registration_source:
        distribution_name = register_plugin(
            registration_source,
            entry_point_group=entry_point_group,
            additional_entry_point_groups=additional_entry_point_groups,
        )
        print(f"Registered plugin: {distribution_name}")
        return True
    if unregistration_source:
        distribution_name = unregister_plugin(
            unregistration_source, entry_point_group=entry_point_group
        )
        print(f"Unregistered plugin: {distribution_name}")
        return True
    return False
