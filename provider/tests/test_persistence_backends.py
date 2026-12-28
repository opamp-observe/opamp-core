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

"""Exercise the shared persistence contract with file and SQLite stores."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from opamp_provider import app as provider_app
from opamp_provider import config as provider_config
from opamp_provider.app import app
from opamp_provider.config import ProviderConfig, ProviderStatePersistenceConfig
from opamp_provider.persistence import (
    RESTORE_AUTO,
    DatabaseStatePersistence,
    FileStatePersistence,
    StatePersistence,
    create_state_persistence,
)
from opamp_provider.persistence.app_persistence import PersistenceTracker
from opamp_provider.state import ClientStore


def test_abstract_backend_requires_implementation() -> None:
    """Reject direct construction when storage operations are absent."""
    with pytest.raises(TypeError):
        StatePersistence()


@pytest.mark.parametrize("backend_name", ["file", "database"])
def test_backend_round_trip_and_retention(tmp_path, backend_name: str) -> None:
    """Persist state, restore the newest checkpoint, and retain two snapshots."""
    config = ProviderStatePersistenceConfig(
        enabled=True,
        backend=backend_name,
        database_path=str(tmp_path / "state.sqlite3"),
        state_file_prefix=str(tmp_path / "state"),
        retention_count=2,
    )
    backend = create_state_persistence(config)
    assert isinstance(backend, DatabaseStatePersistence if backend_name == "database" else FileStatePersistence)
    store = ClientStore()
    started_at = datetime(2026, 4, 9, 10, 30, tzinfo=UTC)
    snapshot_ids = []
    for snapshot_index in range(3):
        store.set_default_heartbeat_frequency(
            40 + snapshot_index,
            max_events=provider_config.DEFAULT_CLIENT_EVENT_HISTORY_SIZE,
            record_event=False,
        )
        snapshot_ids.append(
            backend.save(
                store=store,
                config=config,
                reason="test",
                now=started_at + timedelta(seconds=snapshot_index),
            )
        )
    assert backend.list_snapshots(config=config) == snapshot_ids[1:][::-1]
    assert backend.prune(config=config) == 0
    assert backend.resolve_restore_id(config=config, restore_option=RESTORE_AUTO) == snapshot_ids[-1]
    restored_store = ClientStore()
    summary = backend.restore(store=restored_store, snapshot_id=snapshot_ids[-1])
    assert summary["schema_version"] == 1
    assert restored_store.get_default_heartbeat_frequency() == 42
    with pytest.raises(FileNotFoundError):
        backend.restore(store=ClientStore(), snapshot_id=snapshot_ids[0])


def test_database_disabled_and_invalid_restore_id(tmp_path) -> None:
    """Skip disabled writes and reject identifiers from another backend."""
    config = ProviderStatePersistenceConfig(
        enabled=False, backend="database", database_path=str(tmp_path / "state.sqlite3")
    )
    backend = create_state_persistence(config)
    assert backend.save(store=ClientStore(), config=config, reason="disabled") is None
    assert backend.list_snapshots(config=config) == []
    assert backend.prune(config=config) == 0
    assert not (tmp_path / "state.sqlite3").exists()
    with pytest.raises(FileNotFoundError):
        backend.resolve_restore_id(config=config, restore_option=RESTORE_AUTO)
    with pytest.raises(ValueError, match="invalid SQLite snapshot id"):
        backend.restore(store=ClientStore(), snapshot_id="other:1")
    with pytest.raises(FileNotFoundError):
        backend.restore(store=ClientStore(), snapshot_id="sqlite:1")


def test_persistence_tracker_reports_database_snapshot(tmp_path) -> None:
    """Record a SQLite checkpoint ID and count through the backend factory."""
    config = ProviderStatePersistenceConfig(
        enabled=True, backend="database", database_path=str(tmp_path / "state.sqlite3")
    )
    tracker = PersistenceTracker()
    import logging

    logger = logging.getLogger(__name__)
    tracker.save_state_snapshot(reason="manual", store=ClientStore(), persistence=config, logger=logger)
    assert tracker.status["last_save_status"] == "saved"
    assert str(tracker.status["last_save_path"]).startswith("sqlite:")
    assert tracker.state_snapshot_file_count(persistence=config, logger=logger) == 1


def test_database_config_path_and_environment_precedence(tmp_path, monkeypatch) -> None:
    """Resolve database paths from the config file and honor environment overrides."""
    config_path = tmp_path / "config" / "opamp.json"
    config_path.parent.mkdir()
    config = provider_config._load_state_persistence_config(
        {"state_persistence": {"backend": "database", "database_path": "state/db.sqlite3"}},
        config_path,
    )
    assert config.database_path == str(config_path.parent / "state" / "db.sqlite3")
    monkeypatch.setenv(provider_config.ENV_STATE_BACKEND, "file")
    monkeypatch.setenv(provider_config.ENV_STATE_DATABASE_PATH, "override.sqlite3")
    overridden = provider_config._load_state_persistence_config(
        {"state_persistence": {"backend": "database"}}, config_path
    )
    assert overridden.backend == "file"
    assert overridden.database_path == str(config_path.parent / "override.sqlite3")
    monkeypatch.setenv(provider_config.ENV_STATE_BACKEND, "invalid")
    with pytest.raises(ValueError, match="unsupported state persistence backend"):
        provider_config._load_state_persistence_config({}, config_path)


@pytest.mark.asyncio
async def test_manual_save_endpoint_uses_database_backend(tmp_path) -> None:
    """Save through the public management route and report SQLite snapshot usage."""
    provider_config.set_config(
        ProviderConfig(
            delayed_comms_seconds=60,
            significant_comms_seconds=300,
            webui_port=8080,
            minutes_keep_disconnected=30,
            retry_after_seconds=30,
            client_event_history_size=50,
            log_level="DEBUG",
            state_persistence=ProviderStatePersistenceConfig(
                enabled=True,
                backend="database",
                database_path=str(tmp_path / "state.sqlite3"),
            ),
        )
    )
    async with app.test_client() as client:
        save_response = await client.post("/api/settings/state/save")
        assert save_response.status_code == 200
        save_payload = await save_response.get_json()
        settings_response = await client.get("/api/settings/comms")
        assert settings_response.status_code == 200
        settings_payload = await settings_response.get_json()
    assert save_payload["snapshot_path"].startswith("sqlite:")
    assert settings_payload["state_snapshot_file_count"] == 1


def test_retention_update_prunes_database_using_new_count(tmp_path) -> None:
    """Use the new setting when pruning rows before global config is replaced."""
    persistence = ProviderStatePersistenceConfig(
        enabled=True,
        backend="database",
        database_path=str(tmp_path / "state.sqlite3"),
        retention_count=5,
    )
    provider_config.set_config(
        ProviderConfig(
            delayed_comms_seconds=60,
            significant_comms_seconds=300,
            webui_port=8080,
            minutes_keep_disconnected=30,
            retry_after_seconds=30,
            client_event_history_size=50,
            log_level="DEBUG",
            state_persistence=persistence,
        )
    )
    backend = create_state_persistence(persistence)
    for snapshot_index in range(3):
        backend.save(store=ClientStore(), config=persistence, reason=f"snapshot-{snapshot_index}")
    assert provider_app._prune_snapshots_for_backend(
        state_file_prefix=persistence.state_file_prefix, retention_count=2
    ) == 1
    assert len(backend.list_snapshots(config=persistence)) == 2


def test_persisted_database_path_stays_relative_to_config(tmp_path) -> None:
    """Keep an in-tree SQLite path portable when provider settings are saved."""
    config_path = tmp_path / "opamp.json"
    config_path.write_text('{"provider": {}}', encoding="utf-8")
    persistence = ProviderStatePersistenceConfig(
        backend="database", database_path=str(tmp_path / "runtime" / "state.sqlite3")
    )
    config = ProviderConfig(
        delayed_comms_seconds=60,
        significant_comms_seconds=300,
        webui_port=8080,
        minutes_keep_disconnected=30,
        retry_after_seconds=30,
        client_event_history_size=50,
        log_level="DEBUG",
        state_persistence=persistence,
    )
    provider_config.persist_provider_config(config, config_path=config_path)
    persisted = json.loads(config_path.read_text(encoding="utf-8"))
    assert persisted["provider"]["state_persistence"]["database_path"] == str(
        (tmp_path / "runtime" / "state.sqlite3").relative_to(tmp_path)
    )


def test_database_restore_tolerates_schema_mismatch(tmp_path, caplog) -> None:
    """Warn on a version mismatch while importing a compatible checkpoint."""
    config = ProviderStatePersistenceConfig(
        enabled=True, backend="database", database_path=str(tmp_path / "state.sqlite3")
    )
    backend = create_state_persistence(config)
    snapshot_id = backend.save(store=ClientStore(), config=config, reason="version-test")
    with sqlite3.connect(config.database_path) as connection:
        connection.execute(
            "UPDATE provider_snapshots SET schema_version = ? WHERE id = ?",
            (999, int(snapshot_id.removeprefix("sqlite:"))),
        )
    result = backend.restore(store=ClientStore(), snapshot_id=snapshot_id)
    assert result["schema_version"] == 999
    assert "state snapshot schema mismatch" in caplog.text
