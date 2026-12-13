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

from __future__ import annotations

import re
from pathlib import Path

from opamp_dev_tools.version_metadata import (
    COMPONENT_VERSION_TARGETS,
    SECONDARY_COMPONENT_VERSION_TARGETS,
)
from opamp_dev_tools.versioning import VERSION_TARGETS


def test_version_targets_cover_primary_component_metadata_files() -> None:
    """Verify repository version updates cover shared and suite package metadata."""
    target_paths = {target.path for target in VERSION_TARGETS}
    assert "cli/pyproject.toml" in target_paths
    assert "cli/src/opamp_cli/version.json" in target_paths
    assert "provider/pyproject.toml" in target_paths
    assert "config-service/build_config.py" in target_paths
    assert "catalog-service/pyproject.toml" in target_paths
    assert "client-config-generator-service/pyproject.toml" in target_paths
    assert (
        "client-config-generator-service/src/client_config_generator_service/__init__.py"
        in target_paths
    )
    assert "shared/pyproject.toml" in target_paths
    assert "opamp-suite/pyproject.toml" in target_paths
    assert "opamp-suite/src/opamp_suite/__init__.py" in target_paths
    assert "catalog-service/setup.py" not in target_paths


def test_version_targets_update_both_cli_resource_version_fields() -> None:
    """Keep the developer-tools version setter aligned with the CLI release resource."""
    cli_resource_path = "cli/src/opamp_cli/version.json"
    resource_targets = [target for target in VERSION_TARGETS if target.path == cli_resource_path]
    updated_resource = '{\n  "effective_label": "0.7.0",\n  "version": "0.7.0"\n}\n'

    assert len(resource_targets) == 2
    for target in resource_targets:
        updated_resource, replacements = re.subn(
            target.pattern,
            target.replacement.format(version="0.8.0"),
            updated_resource,
            flags=re.MULTILINE,
        )
        assert replacements == 1

    assert '"effective_label": "0.8.0"' in updated_resource
    assert '"version": "0.8.0"' in updated_resource


def test_precommit_stages_every_generated_version_resource() -> None:
    """Keep the hook's staged paths in sync with the Git metadata generator."""
    hook_path = Path(__file__).resolve().parents[2] / ".githooks" / "pre-commit"
    hook_text = hook_path.read_text(encoding="utf-8")
    assert "\ngit add \\" in hook_text
    staged_paths = set(
        re.findall(r'"\$\{REPO_ROOT\}/([^"]+)"', hook_text.split("\ngit add \\", 1)[1])
    )
    generated_paths = set(COMPONENT_VERSION_TARGETS.values())
    for secondary_paths in SECONDARY_COMPONENT_VERSION_TARGETS.values():
        generated_paths.update(secondary_paths)

    assert generated_paths <= staged_paths


def test_suite_dependency_pin_target_updates_all_core_versions() -> None:
    """Verify the suite profile dependency regex updates each core package pin."""
    suite_pin_target = next(
        target
        for target in VERSION_TARGETS
        if target.path == "opamp-suite/pyproject.toml" and "catalog-service|" in target.pattern
    )
    original = (
        '"catalog-service==0.6.0"\n'
        '"client-config-generator-service==0.6.0"\n'
        '"config-service==0.6.0"\n'
        '"opamp-consumer==0.6.0"\n'
        '"opamp-server==0.6.0"\n'
    )

    updated = re.sub(
        suite_pin_target.pattern,
        suite_pin_target.replacement.format(version="0.7.0"),
        original,
    )

    assert "0.6.0" not in updated
    assert updated.count("0.7.0") == 5
