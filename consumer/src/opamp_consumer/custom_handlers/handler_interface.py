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

"""Interface for custom OpAMP message handling."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from opamp_consumer.exceptions import CommandException
from opamp_consumer.proto import opamp_pb2

if TYPE_CHECKING:
    from opamp_consumer.abstract_client import OpAMPClientData
    from opamp_consumer.opamp_client_interface import OpAMPClientInterface

UTF8_ENCODING = "utf-8"  # Text encoding used to decode custom-message payload bytes.
DECODE_ERRORS_REPLACE = "replace"  # Decode error strategy for malformed payload bytes.
PAYLOAD_ACTION_KEY = "action"  # JSON payload key used to select handler action.
EXECUTION_SYNC = "sync"
EXECUTION_ASYNC = "async"
COMMAND_RECEIVED_KEY = "Command-received"
COMMAND_EXECUTED_DTG_KEY = "Command-executed-dtg"
COMMAND_RESULT_KEY = "Command-result"
RESULT_DATA_KEY = "data"
DEFAULT_RESPONSE_TYPE = "result"
NANOSECONDS_PER_MILLISECOND = 1_000_000


class CommandHandlerInterface(ABC):
    """Defines the command handler contract for custom messages."""

    @abstractmethod
    def set_client_data(self, data: OpAMPClientData) -> None:
        """Provide the handler with OpAMP client data."""

    @abstractmethod
    def get_reverse_fqdn(self) -> str:
        """Return the reverse-FQDN for this command handler."""

    @abstractmethod
    def set_custom_message_handler(self, custom_message: opamp_pb2.CustomMessage) -> None:
        """Set the custom message payload to be processed by execute()."""

    @abstractmethod
    def execute(
        self, opamp_client: OpAMPClientInterface
    ) -> opamp_pb2.CustomMessage | CommandException | None:
        """Execute command logic and return its optional response or failure."""


class CustomMessageHandlerInterface(CommandHandlerInterface):
    """Defines the contract for custom message handlers."""

    execution_mode = EXECUTION_SYNC  # Default execution strategy for handler actions.
    supports_response = False  # Whether this handler can return an upstream result.

    def __init__(self) -> None:
        """Initialize storage for the latest custom message payload."""
        self._custom_message: opamp_pb2.CustomMessage | None = None

    @abstractmethod
    def get_fqdn(self) -> str:
        """Return the fully-qualified domain name for this handler."""

    @abstractmethod
    def handle_message(self, message: str, message_type: str) -> None:
        """Handle an inbound message and type string."""

    @abstractmethod
    def execute_action(
        self, action: str, opamp_client: OpAMPClientInterface
    ) -> opamp_pb2.CustomMessage | dict[str, Any] | None:
        """Execute a named action and optionally return structured result data."""

    def build_command_received(self) -> dict[str, Any]:
        """Return the decoded inbound command object for the response payload."""
        if self._custom_message is None:
            return {}
        payload_text = bytes(self._custom_message.data or b"").decode(
            UTF8_ENCODING, errors=DECODE_ERRORS_REPLACE
        )
        try:
            payload_data = json.loads(payload_text)
        except json.JSONDecodeError:
            return {}
        return payload_data if isinstance(payload_data, dict) else {}

    def build_command_executed_dtg(self) -> int:
        """Return the command completion time in milliseconds since the Unix epoch."""
        return time.time_ns() // NANOSECONDS_PER_MILLISECOND

    def build_command_result(
        self, action_result: opamp_pb2.CustomMessage | dict[str, Any] | None
    ) -> dict[str, Any]:
        """Return result details; command implementations may override this method.

        Args:
            action_result: Result produced by the command action, if any.
        """
        if action_result is None:
            return {}
        if isinstance(action_result, dict):
            return action_result
        result_text = bytes(action_result.data or b"").decode(
            UTF8_ENCODING, errors=DECODE_ERRORS_REPLACE
        )
        try:
            result_data = json.loads(result_text)
        except json.JSONDecodeError:
            return {RESULT_DATA_KEY: result_text}
        return result_data if isinstance(result_data, dict) else {RESULT_DATA_KEY: result_data}

    def create_custom_response(
        self, action_result: opamp_pb2.CustomMessage | dict[str, Any] | None
    ) -> opamp_pb2.CustomMessage:
        """Build a JSON response from the received command, completion time, and result.

        Args:
            action_result: Optional result returned by the command implementation.
        """
        response_data = {
            COMMAND_RECEIVED_KEY: self.build_command_received(),
            COMMAND_EXECUTED_DTG_KEY: self.build_command_executed_dtg(),
            COMMAND_RESULT_KEY: self.build_command_result(action_result),
        }
        response_type = (
            action_result.type
            if isinstance(action_result, opamp_pb2.CustomMessage) and action_result.type
            else DEFAULT_RESPONSE_TYPE
        )
        return opamp_pb2.CustomMessage(
            capability=self.get_reverse_fqdn(),
            type=response_type,
            data=json.dumps(response_data, sort_keys=True).encode(UTF8_ENCODING),
        )

    def get_reverse_fqdn(self) -> str:
        """Return the reverse-FQDN used for capability lookup."""
        return self.get_fqdn()

    def set_custom_message_handler(self, custom_message: opamp_pb2.CustomMessage) -> None:
        """Store the inbound custom message for execute()."""
        self._custom_message = opamp_pb2.CustomMessage()
        self._custom_message.CopyFrom(custom_message)

    def execute(
        self, opamp_client: OpAMPClientInterface
    ) -> opamp_pb2.CustomMessage | CommandException | None:
        """Execute the command and build an allowed structured response."""
        logger = logging.getLogger(__name__)
        fqdn = self.get_reverse_fqdn()
        logger.info("custom handler execute start fqdn=%s", fqdn)
        try:
            if self._custom_message is None:
                return CommandException("No custom message set on command handler")

            message_type = str(self._custom_message.type or "")
            payload_text = bytes(self._custom_message.data or b"").decode(
                UTF8_ENCODING,
                errors=DECODE_ERRORS_REPLACE,
            )
            action = ""
            if payload_text:
                try:
                    payload_data = json.loads(payload_text)
                    if isinstance(payload_data, dict):
                        action = str(payload_data.get(PAYLOAD_ACTION_KEY, "") or "")
                except json.JSONDecodeError:
                    action = ""

            self.handle_message(payload_text, message_type)
            action_result = self.execute_action(action, opamp_client)
            if not self.supports_response or not opamp_client.can_send_custom_response(fqdn):
                return None
            return self.create_custom_response(action_result)
        except Exception as err:  # pragma: no cover - depends on implementation details
            return CommandException(f"Command handler execute failed: {err}")
        finally:
            logger.info("custom handler execute end fqdn=%s", fqdn)
        return None
