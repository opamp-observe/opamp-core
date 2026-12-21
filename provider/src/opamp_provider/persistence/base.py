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

"""Common contract for provider runtime state snapshot stores."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from opamp_provider.config import ProviderStatePersistenceConfig
from opamp_provider.state import ClientStore


class StatePersistence(ABC):
    """Store and retrieve complete provider state snapshots.

    Implementations own snapshot identifiers, retention, and storage details.
    A snapshot identifier returned by ``save`` can be passed to ``restore``.
    """

    @abstractmethod
    def save(
        self,
        *,
        store: ClientStore,
        config: ProviderStatePersistenceConfig,
        reason: str,
        logger: logging.Logger | None = None,
        now: datetime | None = None,
    ) -> str | None:
        """Save ``store`` using ``config`` and return its identifier.

        ``reason`` identifies the caller in logs; ``now`` allows deterministic saves.
        Disabled persistence returns ``None``. Storage failures are raised.
        """

    @abstractmethod
    def restore(
        self,
        *,
        store: ClientStore,
        snapshot_id: str,
        logger: logging.Logger | None = None,
    ) -> dict[str, Any]:
        """Load ``snapshot_id`` into ``store`` and return restore metadata.

        ``logger`` receives diagnostics; invalid or missing snapshots raise.
        """

    @abstractmethod
    def list_snapshots(self, *, config: ProviderStatePersistenceConfig) -> list[str]:
        """Return snapshot identifiers for ``config``, newest first."""

    @abstractmethod
    def prune(
        self,
        *,
        config: ProviderStatePersistenceConfig,
        logger: logging.Logger | None = None,
    ) -> int:
        """Remove snapshots beyond ``config.retention_count`` and return the count."""

    def resolve_restore_id(
        self, *, config: ProviderStatePersistenceConfig, restore_option: str | None
    ) -> str:
        """Use an explicit identifier or find the newest snapshot for ``config``."""
        if restore_option and restore_option != RESTORE_AUTO:
            return restore_option
        snapshots = self.list_snapshots(config=config)
        if not snapshots:
            raise FileNotFoundError("no provider state snapshots found")
        return snapshots[0]


RESTORE_AUTO = "__AUTO__"  # CLI sentinel selecting the newest snapshot.
