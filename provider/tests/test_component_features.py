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

import json
import logging
from pathlib import Path
from types import SimpleNamespace

from opamp_provider import component_features
from opamp_provider.component_features import (
    register_provider_component_entries,
    resolve_provider_component_entries,
    ui_menu_items_from_component_entries,
)
from shared.opamp_config import ComponentEntryPoint

CLIENT_CONFIG_GENERATOR_ENTRY_POINT = (
    "client_config_generator_service.opamp_integration:register_client_config_generator_feature"
)
CLIENT_CONFIG_GENERATOR_LABEL = "Client Config Generator"
CLIENT_CONFIG_GENERATOR_URL = "/client-config-generator-service/ui"
COMPONENT_ENTRY_POINTS_KEY = "component-entry-points"
OPAMP_KEY = "opamp"
QUART_KEY = "quart"


def test_provider_component_entries_and_menu_items_support_labels_and_urls(tmp_path: Path) -> None:
    config_path = tmp_path / "opamp.json"
    config_path.write_text(
        json.dumps(
            {
                "component-entry-points": {
                    "quart": [
                        {
                            "entry_point": "pkg.alpha:register",
                            "label": "Alpha UI",
                            "url": "/alpha/ui",
                            "enabled": True,
                        },
                        {
                            "entry_point": "pkg.disabled:register",
                            "label": "Disabled",
                            "url": "/disabled",
                            "enabled": False,
                        },
                        "pkg.legacy:register",
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    entries = resolve_provider_component_entries(config_path=config_path)
    assert [entry.entry_point for entry in entries] == [
        "pkg.alpha:register",
        "pkg.legacy:register",
    ]

    menu_items = ui_menu_items_from_component_entries(entries)
    assert len(menu_items) == 1
    assert menu_items[0].entry_point == "pkg.alpha:register"
    assert menu_items[0].label == "Alpha UI"
    assert menu_items[0].url == "/alpha/ui"
    assert menu_items[0].target == "_self"


def test_provider_component_entries_include_catalog_entry_when_enabled(tmp_path: Path) -> None:
    config_path = tmp_path / "opamp.json"
    config_path.write_text(
        json.dumps(
            {
                "opamp": {
                    "config_catalog": {
                        "enabled": True,
                        "menu_label": "Config Catalog",
                        "route_path": "/catalog",
                        "help_path": "/catalog/help",
                        "sources": [
                            {
                                "folder": "configs",
                                "extensions": [".yaml"],
                            }
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    entries = resolve_provider_component_entries(config_path=config_path)
    assert any(entry.entry_point == "catalog_service.opamp_integration:register_catalog_feature" for entry in entries)

    menu_items = ui_menu_items_from_component_entries(entries)
    catalog_item = next(item for item in menu_items if item.label == "Config Catalog")
    assert catalog_item.url == "/catalog"


def test_default_provider_config_includes_client_config_generator() -> None:
    """Verify default opamp-server configuration exposes the generator plugin."""
    repo_root = Path(__file__).resolve().parents[2]
    config_path = repo_root / "config" / "opamp.json"
    payload = json.loads(config_path.read_text(encoding="utf-8"))

    entries = resolve_provider_component_entries(config_path=config_path)
    entry_points = [entry.entry_point for entry in entries]
    assert CLIENT_CONFIG_GENERATOR_ENTRY_POINT in entry_points

    menu_items = ui_menu_items_from_component_entries(entries)
    generator_item = next(
        item for item in menu_items if item.entry_point == CLIENT_CONFIG_GENERATOR_ENTRY_POINT
    )
    assert generator_item.label == CLIENT_CONFIG_GENERATOR_LABEL
    assert generator_item.url == CLIENT_CONFIG_GENERATOR_URL

    configured_entries = payload[COMPONENT_ENTRY_POINTS_KEY][QUART_KEY]
    assert any(
        item.get("entry_point") == CLIENT_CONFIG_GENERATOR_ENTRY_POINT
        and item.get("enabled") is True
        for item in configured_entries
    )
    assert "client_config_generator" in payload[OPAMP_KEY]


def test_menu_excludes_configured_feature_that_did_not_register() -> None:
    """Keep a missing optional plugin out of the provider's Feature menu."""
    entries = [
        ComponentEntryPoint(
            entry_point=CLIENT_CONFIG_GENERATOR_ENTRY_POINT,
            label=CLIENT_CONFIG_GENERATOR_LABEL,
            url=CLIENT_CONFIG_GENERATOR_URL,
        ),
        ComponentEntryPoint(entry_point="pkg.available:register", label="Available", url="/available"),
    ]

    menu_items = ui_menu_items_from_component_entries(
        entries,
        registered_entry_points=["pkg.available:register"],
    )

    assert [item.label for item in menu_items] == ["Available"]


def test_registration_continues_after_optional_component_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Register available features even when an earlier optional plugin fails."""
    entries = [
        ComponentEntryPoint(entry_point="pkg.missing:register"),
        ComponentEntryPoint(entry_point="pkg.available:register"),
        ComponentEntryPoint(entry_point="pkg.available:register"),
    ]

    def configured_entries(*, config_path: Path) -> list[ComponentEntryPoint]:
        """Return test entries for any config path without reading a file.

        Args:
            config_path: Ignored path supplied by the provider registration helper.
        """
        del config_path
        return entries

    def register_one_component(app, *, entries):
        """Simulate an import failure for the first configured component.

        Args:
            app: Ignored host application.
            entries: The single component selected for registration.
        """
        del app
        entry_point = entries[0].entry_point
        if entry_point == "pkg.missing:register":
            raise ImportError(entry_point)
        return [entry_point]

    monkeypatch.setattr(component_features, "resolve_provider_component_entries", configured_entries)
    monkeypatch.setattr(component_features, "register_component_entry_points", register_one_component)

    registered, configured = register_provider_component_entries(
        app=object(),
        config_path=tmp_path / "opamp.json",
        logger=logging.getLogger(__name__),
    )

    assert registered == ["pkg.available:register"]
    assert configured == entries


def test_provider_discovers_installed_plugin_entry_points(tmp_path: Path, monkeypatch) -> None:
    """Include installed provider callbacks without requiring a config edit."""
    config_path = tmp_path / "opamp.json"
    config_path.write_text("{}", encoding="utf-8")

    class FakeEntryPoints(list):
        """Provide the select API used by modern importlib metadata."""

        def select(self, *, group: str) -> list[SimpleNamespace]:
            """Return plugin entries for the requested provider group.

            Args:
                group: Installed entry point group name.
            """
            assert group == component_features.PROVIDER_PLUGIN_ENTRY_POINT_GROUP
            return [SimpleNamespace(value="example_plugin:register")]

    monkeypatch.setattr(component_features.metadata, "entry_points", FakeEntryPoints)
    entries = resolve_provider_component_entries(config_path=config_path)
    assert [entry.entry_point for entry in entries] == ["example_plugin:register"]
