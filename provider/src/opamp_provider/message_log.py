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

"""Record provider OpAMP exchanges in a separate rotating JSONL file."""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from google.protobuf.json_format import MessageToDict
from google.protobuf.message import Message

from opamp_provider.config import ProviderMessageLogConfig

TIMESTAMP_KEY = "timestamp"
DIRECTION_KEY = "direction"
PAYLOAD_KEY = "payload"
DIRECTION_AGENT_TO_SERVER = "AgentToServer"
DIRECTION_SERVER_TO_AGENT = "ServerToAgent"
UTF8_ENCODING = "utf-8"
LOG_RECORD_NAME = "opamp_provider.message_log"
LOG_RECORD_LEVEL = logging.DEBUG

_lock = threading.RLock()
_MESSAGE_LOG_HANDLER: RotatingFileHandler | None = None


def configure_message_log(config: ProviderMessageLogConfig) -> None:
    """Replace the active file handler without changing application logging.

    Parameters:
        config: Validated path, enable flag, and size-rotation settings.
    """
    global _MESSAGE_LOG_HANDLER  # pylint: disable=global-statement
    with _lock:
        if _MESSAGE_LOG_HANDLER is not None:
            _MESSAGE_LOG_HANDLER.close()
            _MESSAGE_LOG_HANDLER = None
        if not config.enabled:
            return
        path = Path(config.file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            path,
            maxBytes=config.max_bytes,
            backupCount=config.backup_count,
            encoding=UTF8_ENCODING,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        _MESSAGE_LOG_HANDLER = handler


def record_message(direction: str, message: Message) -> None:
    """Write one parsed protobuf message as a single UTC JSON line.

    Parameters:
        direction: Either ``AgentToServer`` or ``ServerToAgent``.
        message: Parsed OpAMP protobuf message sent or received by the provider.
    """
    with _lock:
        if _MESSAGE_LOG_HANDLER is None:
            return
        if direction not in {DIRECTION_AGENT_TO_SERVER, DIRECTION_SERVER_TO_AGENT}:
            raise ValueError(f"unsupported OpAMP message direction: {direction}")
        entry = {
            TIMESTAMP_KEY: datetime.now(UTC).isoformat(timespec="milliseconds"),
            DIRECTION_KEY: direction,
            PAYLOAD_KEY: MessageToDict(message, preserving_proto_field_name=True),
        }
        record = logging.LogRecord(
            name=LOG_RECORD_NAME,
            level=LOG_RECORD_LEVEL,
            pathname=__file__,
            lineno=0,
            msg=json.dumps(entry, separators=(",", ":"), ensure_ascii=False),
            args=(),
            exc_info=None,
        )
        _MESSAGE_LOG_HANDLER.handle(record)
