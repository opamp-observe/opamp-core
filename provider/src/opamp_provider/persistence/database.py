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

"""SQLite implementation of provider runtime state snapshot persistence."""

from __future__ import annotations

import json
import logging
import pathlib
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from opamp_provider.config import ProviderStatePersistenceConfig
from opamp_provider.metrics import PROVIDER_METRICS
from opamp_provider.persistence.base import StatePersistence
from opamp_provider.persistence.file import (
    KEY_SAVED_AT_UTC,
    KEY_SCHEMA_VERSION,
    KEY_SNAPSHOT_PATH,
    METRIC_CHECKPOINT,
    SCHEMA_VERSION,
    _checkpoint_timestamp,
)
from opamp_provider.state import ClientStore

SNAPSHOT_ID_PREFIX = "sqlite:"
BACKEND_SQLITE = "sqlite"
LABEL_BACKEND = "backend"
LABEL_OP = "op"
LABEL_OPERATION = "operation"
LABEL_RESULT = "result"
METRIC_MUTATIONS = "opamp_provider_persistence_mutations_total"
METRIC_RESTORE = "opamp_provider_restore_operations_total"
METRIC_FAILURES = "opamp_provider_persistence_failures_total"
SQL_CREATE = (
    "CREATE TABLE IF NOT EXISTS provider_snapshots ("
    "id INTEGER PRIMARY KEY AUTOINCREMENT, saved_at_utc TEXT NOT NULL, "
    "schema_version INTEGER NOT NULL, provider_state TEXT NOT NULL)"
)
SQL_INSERT = (
    "INSERT INTO provider_snapshots (saved_at_utc, schema_version, provider_state) "
    "VALUES (?, ?, ?)"
)
SQL_LIST = "SELECT id FROM provider_snapshots ORDER BY id DESC"
SQL_SELECT = (
    "SELECT saved_at_utc, schema_version, provider_state "
    "FROM provider_snapshots WHERE id = ?"
)
SQL_PRUNE = (
    "DELETE FROM provider_snapshots WHERE id NOT IN "
    "(SELECT id FROM provider_snapshots ORDER BY id DESC LIMIT ?)"
)


class DatabaseStatePersistence(StatePersistence):
    """Keep complete provider state checkpoints in a local SQLite database.

    The configured database path is the single durable store. SQLite transactions
    make each checkpoint and retention operation atomic across process restarts.
    """

    def __init__(self, config: ProviderStatePersistenceConfig) -> None:
        """Keep ``config`` for restore calls, which receive only a snapshot ID."""
        self._config = config  # Storage location and retention for this backend instance.

    def _connect(self, config: ProviderStatePersistenceConfig) -> sqlite3.Connection:
        """Open ``config.database_path`` and create the snapshot table if needed."""
        database_path = pathlib.Path(config.database_path)
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(database_path)
        connection.execute(SQL_CREATE)
        return connection

    def save(
        self,
        *,
        store: ClientStore,
        config: ProviderStatePersistenceConfig,
        reason: str,
        logger: logging.Logger | None = None,
        now: datetime | None = None,
    ) -> str | None:
        """Insert ``store`` as one checkpoint and prune using ``config`` retention.

        ``reason`` is logged for diagnostics; ``now`` sets the checkpoint time.
        """
        if not config.enabled:
            return None
        saved_at = (now or datetime.now(UTC)).replace(microsecond=0).isoformat()
        state_json = json.dumps(store.export_persisted_state())
        try:
            with closing(self._connect(config)) as connection:
                with connection:
                    cursor = connection.execute(SQL_INSERT, (saved_at, SCHEMA_VERSION, state_json))
                    snapshot_id = f"{SNAPSHOT_ID_PREFIX}{cursor.lastrowid}"
                    connection.execute(SQL_PRUNE, (max(1, config.retention_count),))
            PROVIDER_METRICS.increment_counter(
                METRIC_MUTATIONS, labels={LABEL_BACKEND: BACKEND_SQLITE, LABEL_OP: "save"}
            )
            PROVIDER_METRICS.set_runtime_gauge(METRIC_CHECKPOINT, _checkpoint_timestamp(saved_at))
            PROVIDER_METRICS.capture_gauge_series(store)
            (logger or logging.getLogger(__name__)).debug(
                "state snapshot saved reason=%s id=%s", reason, snapshot_id
            )
            return snapshot_id
        except Exception:
            PROVIDER_METRICS.increment_counter(
                METRIC_FAILURES,
                labels={LABEL_BACKEND: BACKEND_SQLITE, LABEL_OPERATION: "snapshot_save"},
            )
            raise

    def restore(
        self,
        *,
        store: ClientStore,
        snapshot_id: str,
        logger: logging.Logger | None = None,
    ) -> dict[str, Any]:
        """Restore ``snapshot_id`` into ``store`` from this database.

        ``logger`` records compatible schema mismatches and successful restores.
        """
        if not snapshot_id.startswith(SNAPSHOT_ID_PREFIX):
            raise ValueError(f"invalid SQLite snapshot id: {snapshot_id}")
        identifier = int(snapshot_id.removeprefix(SNAPSHOT_ID_PREFIX))
        try:
            if not pathlib.Path(self._config.database_path).is_file():
                raise FileNotFoundError(self._config.database_path)
            with closing(self._connect(self._config)) as connection:
                row = connection.execute(SQL_SELECT, (identifier,)).fetchone()
            if row is None:
                raise FileNotFoundError(f"snapshot not found: {snapshot_id}")
            saved_at, schema_version, state_json = row
            if schema_version != SCHEMA_VERSION:
                (logger or logging.getLogger(__name__)).warning(
                    "state snapshot schema mismatch id=%s expected=%s actual=%s",
                    snapshot_id, SCHEMA_VERSION, schema_version,
                )
            summary = store.import_persisted_state(json.loads(state_json))
            PROVIDER_METRICS.increment_counter(
                METRIC_RESTORE, labels={LABEL_BACKEND: BACKEND_SQLITE, LABEL_RESULT: "success"}
            )
            PROVIDER_METRICS.set_runtime_gauge(
                METRIC_CHECKPOINT, _checkpoint_timestamp(saved_at)
            )
            PROVIDER_METRICS.capture_gauge_series(store)
            (logger or logging.getLogger(__name__)).debug(
                "state snapshot restored id=%s", snapshot_id
            )
            return {
                KEY_SNAPSHOT_PATH: snapshot_id,
                KEY_SCHEMA_VERSION: schema_version,
                KEY_SAVED_AT_UTC: saved_at,
                **summary,
            }
        except Exception:
            PROVIDER_METRICS.increment_counter(
                METRIC_RESTORE, labels={LABEL_BACKEND: BACKEND_SQLITE, LABEL_RESULT: "failure"}
            )
            raise

    def list_snapshots(self, *, config: ProviderStatePersistenceConfig) -> list[str]:
        """List snapshot IDs from ``config.database_path`` newest first."""
        if not pathlib.Path(config.database_path).is_file():
            return []
        with closing(self._connect(config)) as connection:
            return [f"{SNAPSHOT_ID_PREFIX}{row[0]}" for row in connection.execute(SQL_LIST)]

    def prune(
        self,
        *,
        config: ProviderStatePersistenceConfig,
        logger: logging.Logger | None = None,
    ) -> int:
        """Delete excess rows using ``config.retention_count``; log the count."""
        if not pathlib.Path(config.database_path).is_file():
            return 0
        with closing(self._connect(config)) as connection:
            with connection:
                cursor = connection.execute(SQL_PRUNE, (max(1, config.retention_count),))
        removed = max(0, cursor.rowcount)
        (logger or logging.getLogger(__name__)).debug("pruned SQLite snapshots count=%s", removed)
        return removed
