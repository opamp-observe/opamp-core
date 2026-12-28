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

"""Compatibility functions for existing provider JSON snapshot callers."""

from opamp_provider.persistence.base import RESTORE_AUTO
from opamp_provider.persistence.file import (
    list_snapshot_files,
    prune_snapshot_files,
    resolve_restore_snapshot_path,
    restore_state_snapshot,
    save_state_snapshot,
)

__all__ = [
    "RESTORE_AUTO",
    "list_snapshot_files",
    "prune_snapshot_files",
    "resolve_restore_snapshot_path",
    "restore_state_snapshot",
    "save_state_snapshot",
]
