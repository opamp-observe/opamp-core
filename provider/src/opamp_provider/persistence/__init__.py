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

"""Provider state persistence implementations and backend selection."""

from opamp_provider.config import (
    STATE_BACKEND_DATABASE,
    STATE_BACKEND_FILE,
    ProviderStatePersistenceConfig,
)
from opamp_provider.persistence.base import RESTORE_AUTO, StatePersistence
from opamp_provider.persistence.database import DatabaseStatePersistence
from opamp_provider.persistence.file import FileStatePersistence


def create_state_persistence(config: ProviderStatePersistenceConfig) -> StatePersistence:
    """Select a durable snapshot backend from ``config.backend``."""
    if config.backend == STATE_BACKEND_FILE:
        return FileStatePersistence()
    if config.backend == STATE_BACKEND_DATABASE:
        return DatabaseStatePersistence(config)
    raise ValueError(f"unsupported state persistence backend: {config.backend}")


__all__ = [
    "DatabaseStatePersistence",
    "FileStatePersistence",
    "RESTORE_AUTO",
    "StatePersistence",
    "create_state_persistence",
]
