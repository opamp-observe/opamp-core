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

"""Unit tests for packaged CLI version metadata."""

from __future__ import annotations

import json
import re
from importlib import resources
from pathlib import Path

from opamp_cli import component_version

PYPROJECT_PATH = Path(__file__).resolve().parents[1] / "pyproject.toml"
PROJECT_VERSION_PATTERN = re.compile(r'^version = "(?P<version>\d+\.\d+\.\d+)"$', re.MULTILINE)
KEY_EFFECTIVE_LABEL = "effective_label"


def _package_version() -> str:
    """Read the release version declared by the CLI package metadata."""
    metadata_text = PYPROJECT_PATH.read_text(encoding="utf-8")
    version_match = PROJECT_VERSION_PATTERN.search(metadata_text)
    assert version_match is not None
    return version_match.group("version")


def test_component_version_text_reads_packaged_resource() -> None:
    """Packaged metadata should be returned for the CLI version surface."""
    assert component_version.component_version_text() == _package_version()


def test_cli_version_label_matches_package_version() -> None:
    """Keep the wheel's version label aligned with its distribution version."""
    resource_text = resources.files("opamp_cli").joinpath("version.json").read_text(
        encoding="utf-8"
    )
    payload = json.loads(resource_text)
    assert payload[KEY_EFFECTIVE_LABEL] == payload[component_version.KEY_VERSION]
    assert payload[component_version.KEY_VERSION] == _package_version()


def test_component_version_text_falls_back_for_invalid_json(monkeypatch) -> None:
    """Damaged package metadata should produce a stable non-failing value."""

    class _InvalidVersionResource:
        """Provide invalid JSON through the importlib resource interface."""

        def joinpath(self, _resource_name: str) -> _InvalidVersionResource:
            """Return the same fake resource for the requested child name."""
            return self

        def read_text(self, *, encoding: str) -> str:
            """Return malformed JSON while accepting the resource encoding parameter."""
            assert encoding == "utf-8"
            return "not-json"

    monkeypatch.setattr(
        component_version.resources,
        "files",
        lambda _package_name: _InvalidVersionResource(),
    )

    assert component_version.component_version_text() == component_version.UNKNOWN_VERSION


def test_component_version_text_falls_back_for_missing_version(monkeypatch) -> None:
    """A valid metadata object without a version should use the stable fallback."""

    class _MissingVersionResource:
        """Provide metadata without a version through the resource interface."""

        def joinpath(self, _resource_name: str) -> _MissingVersionResource:
            """Return the same fake resource for the requested child name."""
            return self

        def read_text(self, *, encoding: str) -> str:
            """Return valid JSON that deliberately omits the version field."""
            assert encoding == "utf-8"
            return '{"component": "cli"}'

    monkeypatch.setattr(
        component_version.resources,
        "files",
        lambda _package_name: _MissingVersionResource(),
    )

    assert component_version.component_version_text() == component_version.UNKNOWN_VERSION


def test_component_version_text_falls_back_for_non_object_json(monkeypatch) -> None:
    """Valid JSON with the wrong top-level type should use the stable fallback."""

    class _ListVersionResource:
        """Provide a JSON list through the importlib resource interface."""

        def joinpath(self, _resource_name: str) -> _ListVersionResource:
            """Return the same fake resource for the requested child name."""
            return self

        def read_text(self, *, encoding: str) -> str:
            """Return valid non-object JSON while checking the requested encoding."""
            assert encoding == "utf-8"
            return "[]"

    monkeypatch.setattr(
        component_version.resources,
        "files",
        lambda _package_name: _ListVersionResource(),
    )

    assert component_version.component_version_text() == component_version.UNKNOWN_VERSION
