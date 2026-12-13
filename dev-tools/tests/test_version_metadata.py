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

"""Tests for release labels in generated component version metadata."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opamp_dev_tools import version_metadata

KEY_EFFECTIVE_LABEL = "effective_label"
KEY_GIT_LABEL = "git_label"
KEY_VERSION = "version"
GIT_COMMIT = "123456789abc"
GIT_COMMIT_DATE = "2026-12-13T12:00:00+00:00"
GIT_LABEL = "v0.7"


def test_generated_labels_follow_each_component_package_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use package releases for labels while keeping the latest Git tag as provenance."""
    package_versions = {
        version_metadata.COMPONENT_SERVER: "0.8.0",
        version_metadata.COMPONENT_BROKER: "0.8.1",
        version_metadata.COMPONENT_CONSUMER: "0.8.2",
        version_metadata.COMPONENT_CONSUMER_SIM: "0.8.3",
    }
    for component, metadata_path_text in version_metadata.COMPONENT_PACKAGE_METADATA_PATHS.items():
        metadata_path = tmp_path / metadata_path_text
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        metadata_path.write_text(
            f'[project]\nname = "{component}"\nversion = "{package_versions[component]}"\n',
            encoding="utf-8",
        )

    monkeypatch.setattr(version_metadata, "_resolve_git_commit", lambda repo_root: GIT_COMMIT)
    monkeypatch.setattr(
        version_metadata,
        "_resolve_git_commit_date",
        lambda repo_root: GIT_COMMIT_DATE,
    )
    monkeypatch.setattr(version_metadata, "_resolve_latest_git_label", lambda repo_root: GIT_LABEL)

    assert version_metadata.main(["--repo-root", str(tmp_path), "--quiet"]) == 0

    for component, resource_path_text in version_metadata.COMPONENT_VERSION_TARGETS.items():
        resource_path = tmp_path / resource_path_text
        payload = json.loads(resource_path.read_text(encoding="utf-8"))
        assert payload[KEY_EFFECTIVE_LABEL] == package_versions[component]
        assert payload[KEY_GIT_LABEL] == GIT_LABEL
        assert payload[KEY_VERSION].startswith(f"{package_versions[component]} {GIT_COMMIT} (")
        for secondary_path_text in version_metadata.SECONDARY_COMPONENT_VERSION_TARGETS.get(
            component, ()
        ):
            secondary_path = tmp_path / secondary_path_text
            assert json.loads(secondary_path.read_text(encoding="utf-8")) == payload


@pytest.mark.parametrize(
    ("metadata_text", "message_fragment"),
    [
        ("[tool.example]\nname = 'server'\n", "no project section"),
        ("[project]\nname = 'server'\n", "no version"),
    ],
)
def test_package_version_requires_project_version(
    tmp_path: Path,
    metadata_text: str,
    message_fragment: str,
) -> None:
    """Fail regeneration when the authoritative package release is unavailable."""
    metadata_path = (
        tmp_path
        / version_metadata.COMPONENT_PACKAGE_METADATA_PATHS[version_metadata.COMPONENT_SERVER]
    )
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    metadata_path.write_text(metadata_text, encoding="utf-8")

    with pytest.raises(ValueError, match=message_fragment):
        version_metadata._read_package_version(tmp_path, version_metadata.COMPONENT_SERVER)
