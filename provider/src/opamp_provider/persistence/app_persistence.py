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

"""Track provider state saves, restores, and autosave eligibility.

The tracker owns only runtime bookkeeping. A configured ``StatePersistence``
backend owns durable snapshots, so the same lifecycle works with files or SQLite.
"""

from __future__ import annotations

import os
import signal
from datetime import UTC, datetime
from typing import Any

from opamp_provider.persistence import create_state_persistence
from opamp_provider.proto import opamp_pb2

KEY_RESTORE_STATUS = "restore_status"
KEY_RESTORE_DETAIL = "restore_detail"
KEY_LAST_SAVE_STATUS = "last_save_status"
KEY_LAST_SAVE_PATH = "last_save_path"
KEY_LAST_SAVE_REASON = "last_save_reason"
KEY_LAST_SAVE_AT = "last_save_at"
STATUS_NOT_REQUESTED = "not_requested"
STATUS_NOT_RUN = "not_run"
STATUS_UNKNOWN = "unknown"
STATUS_SAVED = "saved"
STATUS_FAILED = "failed"
AUTOSAVE_REASON = "autosave_non_heartbeat_opamp"
FIELD_INSTANCE_UID = "instance_uid"
FIELD_SEQUENCE_NUM = "sequence_num"
MIN_AUTOSAVE_INTERVAL_SECONDS = 1


class PersistenceTracker:
    """Track snapshot diagnostics and delay autosave until state has changed.

    ``_status`` is the latest public restore/save metadata. The timestamp in
    ``_last_autosave_eligible_change_at`` starts the autosave interval after
    the first non-heartbeat message in a change window.
    """

    def __init__(self) -> None:
        """Initialize status before any restore, save, or state change occurs."""
        self._last_autosave_eligible_change_at: datetime | None = None
        self._status: dict[str, object] = {
            KEY_RESTORE_STATUS: STATUS_NOT_REQUESTED,
            KEY_RESTORE_DETAIL: "",
            KEY_LAST_SAVE_STATUS: STATUS_NOT_RUN,
            KEY_LAST_SAVE_PATH: None,
            KEY_LAST_SAVE_REASON: None,
            KEY_LAST_SAVE_AT: None,
        }

    @property
    def status(self) -> dict[str, object]:
        """Return a copy of current persistence status metadata."""
        return dict(self._status)

    def set_state_restore_status(self, status: str, detail: str = "") -> None:
        """Record ``status`` and optional ``detail`` after a restore attempt."""
        self._status[KEY_RESTORE_STATUS] = str(status).strip() or STATUS_UNKNOWN
        self._status[KEY_RESTORE_DETAIL] = str(detail or "")

    def record_snapshot_status(
        self,
        *,
        status: str,
        path: str | None,
        reason: str,
        at: datetime | None = None,
    ) -> None:
        """Record save ``status``, identifier ``path``, ``reason``, and UTC ``at``."""
        self._status[KEY_LAST_SAVE_STATUS] = str(status).strip() or STATUS_UNKNOWN
        self._status[KEY_LAST_SAVE_PATH] = path
        self._status[KEY_LAST_SAVE_REASON] = reason
        self._status[KEY_LAST_SAVE_AT] = (
            (at or datetime.now(UTC)).replace(microsecond=0).isoformat()
        )

    def is_heartbeat_only_message(self, agent_msg: opamp_pb2.AgentToServer) -> bool:
        """Check whether ``agent_msg`` has only identity and sequence fields."""
        field_names = {descriptor.name for descriptor, _value in agent_msg.ListFields()}
        if not field_names:
            return False
        return field_names.issubset({FIELD_INSTANCE_UID, FIELD_SEQUENCE_NUM})

    def save_state_snapshot(
        self,
        *,
        reason: str,
        store: Any,
        persistence: Any,
        logger: Any,
    ) -> None:
        """Save ``store`` through ``persistence`` and report errors with ``logger``.

        ``reason`` identifies the trigger. Disabled storage does no work.
        """
        if persistence.enabled is not True:
            return
        now = datetime.now(UTC)
        try:
            path = create_state_persistence(persistence).save(
                store=store,
                config=persistence,
                reason=reason,
                logger=logger,
                now=now,
            )
            self.record_snapshot_status(
                status=STATUS_SAVED,
                path=str(path) if path is not None else None,
                reason=reason,
                at=now,
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.exception("state snapshot save failed reason=%s", reason, exc_info=exc)
            self.record_snapshot_status(
                status=STATUS_FAILED,
                path=None,
                reason=reason,
                at=now,
            )

    def note_non_heartbeat_state_change_and_maybe_autosave(
        self,
        *,
        store: Any,
        persistence: Any,
        logger: Any,
    ) -> None:
        """Save ``store`` after a change has aged for the configured interval.

        ``persistence`` selects the backend and interval; ``logger`` reports failures.
        """
        now = datetime.now(UTC)
        if self._last_autosave_eligible_change_at is None:
            self._last_autosave_eligible_change_at = now

        if persistence.enabled is not True:
            return
        interval = max(
            MIN_AUTOSAVE_INTERVAL_SECONDS,
            int(persistence.autosave_interval_seconds_since_change),
        )
        elapsed = (now - self._last_autosave_eligible_change_at).total_seconds()
        if elapsed < interval:
            return
        self.save_state_snapshot(
            reason=AUTOSAVE_REASON,
            store=store,
            persistence=persistence,
            logger=logger,
        )
        self._last_autosave_eligible_change_at = None

    def state_snapshot_file_count(self, *, persistence: Any, logger: Any) -> int:
        """Count backend snapshots for ``persistence`` and log failures to ``logger``."""
        try:
            return len(create_state_persistence(persistence).list_snapshots(config=persistence))
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.warning("failed counting state snapshot files", exc_info=exc)
            return 0


def request_process_shutdown() -> None:
    """Trigger a process shutdown via SIGINT (fallback to immediate exit)."""
    try:
        os.kill(os.getpid(), signal.SIGINT)
    except Exception:  # pylint: disable=broad-exception-caught
        os._exit(0)
