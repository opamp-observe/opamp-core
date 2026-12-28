# ruff: noqa: S101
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

"""Contract tests for completed custom results on normal OpAMP exchanges."""

from __future__ import annotations

import asyncio
import json
import threading
from importlib import metadata
from pathlib import Path

import pytest

from opamp_consumer.custom_handlers.chatops_command import ChatOpsCommand
from opamp_consumer.custom_handlers.handler_interface import (
    COMMAND_EXECUTED_DTG_KEY,
    COMMAND_RECEIVED_KEY,
    COMMAND_RESULT_KEY,
    PAYLOAD_ACTION_KEY,
    RESULT_DATA_KEY,
    CustomMessageHandlerInterface,
)
from opamp_consumer.custom_handlers.registry import _discover_handler_classes, build_factory_lookup
from opamp_consumer.custom_handlers.result_queue import CustomResultQueue
from opamp_consumer.custom_handlers.shutdowncommand import ShutdownCommand
from opamp_consumer.exceptions import AgentException
from opamp_consumer.fluentbit import client
from opamp_consumer.proto import opamp_pb2

CAPABILITY = "org.example.scan"
OVERRIDE_RESULT_KEY = "processed"
EXECUTED_AT_NANOSECONDS = 1_700_000_000_123_456_789
EXECUTED_AT_MILLISECONDS = 1_700_000_000_123


class _ScanHandler(CustomMessageHandlerInterface):
    """Test handler whose blocking operation is controlled without sleeps."""

    started = threading.Event()
    release = threading.Event()
    supports_response = True  # Test handler is capable of returning a result.

    def set_client_data(self, data) -> None:
        """Accept client data from the factory."""

    def get_fqdn(self) -> str:
        """Return the raw capability name."""
        return CAPABILITY

    def handle_message(self, message: str, message_type: str) -> None:
        """Accept the request envelope before executing its action."""

    def execute_action(self, action: str, opamp_client) -> opamp_pb2.CustomMessage:
        """Hold the worker until the test permits completion."""
        self.started.set()
        self.release.wait(timeout=2)
        return opamp_pb2.CustomMessage(capability=CAPABILITY, type="result", data=b"done")


def test_result_queue_copies_orders_and_bounds_results() -> None:
    """A handler cannot mutate a queued result and cannot overflow the backlog."""
    queue = CustomResultQueue(limit=1)
    original = opamp_pb2.CustomMessage(capability="org.example.scan", type="result", data=b"one")
    queue.enqueue(original)
    original.data = b"changed"
    assert queue.peek().data == b"one"
    try:
        queue.enqueue(original)
    except OverflowError:
        pass
    else:
        raise AssertionError("full queue accepted another result")
    queue.acknowledge()
    assert queue.peek() is None


def test_http_retry_keeps_result_and_uses_normal_message_builder() -> None:
    """The next scheduled send retries a failed result with UID and sequence number."""
    async def scenario() -> None:
        instance = client.OpAMPClient("http://localhost")
        instance._custom_result_queue.enqueue(
            opamp_pb2.CustomMessage(capability="org.example.scan", type="result", data=b"ok")
        )
        attempts: list[opamp_pb2.AgentToServer] = []

        async def send_http(message: opamp_pb2.AgentToServer) -> opamp_pb2.ServerToAgent:
            copy = opamp_pb2.AgentToServer()
            copy.CopyFrom(message)
            attempts.append(copy)
            if len(attempts) == 1:
                raise OSError("offline")
            return opamp_pb2.ServerToAgent(instance_uid=instance.data.uid_instance)

        instance.send_http = send_http
        assert await instance.send() is None
        assert instance._custom_result_queue.peek() is not None
        assert await instance.send() is not None
        assert instance._custom_result_queue.peek() is None
        assert [message.custom_message.data for message in attempts] == [b"ok", b"ok"]
        assert all(message.instance_uid == instance.data.uid_instance for message in attempts)
        assert attempts[1].sequence_num > attempts[0].sequence_num

    asyncio.run(scenario())


def test_async_mode_keeps_event_loop_responsive() -> None:
    """Trusted async configuration runs a blocking scan away from the event loop."""
    async def scenario() -> None:
        _ScanHandler.started.clear()
        _ScanHandler.release.clear()
        instance = client.OpAMPClient("http://localhost")
        instance.config.allow_custom_capabilities = True
        instance.config.allow_custom_responses = True
        instance.config.custom_handler_execution_modes = {CAPABILITY: "async"}
        instance._custom_handler_lookup = {CAPABILITY: _ScanHandler}
        instance.handle_custom_capabilities(opamp_pb2.CustomCapabilities(capabilities=[CAPABILITY]))
        message = opamp_pb2.CustomMessage(capability=CAPABILITY, type="request", data=b"{}")
        instance.handle_custom_message(message)
        assert await asyncio.to_thread(_ScanHandler.started.wait, 1)
        assert instance._custom_result_queue.peek() is None
        _ScanHandler.release.set()
        await asyncio.gather(*instance._custom_handler_tasks)
        result_data = json.loads(instance._custom_result_queue.peek().data)
        assert result_data[COMMAND_RESULT_KEY] == {RESULT_DATA_KEY: "done"}

    asyncio.run(scenario())


def test_installed_entry_point_is_discovered_without_source_folder(monkeypatch, tmp_path) -> None:
    """An installed wheel handler is available even if the source folder is absent."""
    class EntryPoint:
        name = "scan"
        value = "scan:handler"

        @staticmethod
        def load():
            return _ScanHandler

    class EntryPoints:
        @staticmethod
        def select(*, group):
            assert group == "opamp_consumer.custom_handlers"
            return [EntryPoint()]

    monkeypatch.setattr(
        "opamp_consumer.custom_handlers.registry.importlib.metadata.entry_points",
        lambda: EntryPoints(),
    )
    lookup = build_factory_lookup(tmp_path / "absent", allow_custom_capabilities=True)
    assert lookup[CAPABILITY] is _ScanHandler


def test_bundled_handlers_register_only_through_entry_points() -> None:
    """Load bundled handlers from package metadata without folder duplicates."""
    entry_points = {
        entry_point.name: entry_point
        for entry_point in metadata.entry_points().select(group="opamp_consumer.custom_handlers")
    }
    assert entry_points["chatopcommand"].load() is ChatOpsCommand
    assert entry_points["shutdownagent"].load() is ShutdownCommand
    handler_folder = Path(__file__).resolve().parents[1] / "src" / "opamp_consumer" / "custom_handlers"
    scanned_classes = _discover_handler_classes(handler_folder)
    assert ChatOpsCommand not in scanned_classes
    assert ShutdownCommand not in scanned_classes
    lookup = build_factory_lookup(handler_folder, allow_custom_capabilities=True)
    assert lookup[ChatOpsCommand().get_fqdn()] is ChatOpsCommand
    assert lookup[ShutdownCommand().get_fqdn()] is ShutdownCommand


def test_duplicate_installed_handler_capability_is_rejected(monkeypatch, tmp_path) -> None:
    """Two installed registrations cannot claim the same reverse-FQDN."""
    class EntryPoint:
        value = "scan:handler"

        def __init__(self, name: str) -> None:
            self.name = name

        @staticmethod
        def load():
            return _ScanHandler

    class EntryPoints:
        @staticmethod
        def select(*, group):
            assert group == "opamp_consumer.custom_handlers"
            return [EntryPoint("one"), EntryPoint("two")]

    monkeypatch.setattr(
        "opamp_consumer.custom_handlers.registry.importlib.metadata.entry_points",
        lambda: EntryPoints(),
    )
    with pytest.raises(ValueError, match="Duplicate or empty"):
        build_factory_lookup(tmp_path / "absent", allow_custom_capabilities=True)


def test_chatops_failure_is_queued_without_direct_transport_send(monkeypatch) -> None:
    """A legacy handler's failure takes the normal result queue path."""
    from opamp_consumer.custom_handlers.chatops_command import (
        CHATOPS_TAG_KEY,
        HTTP_CODE_KEY,
        ChatOpsCommand,
    )

    monkeypatch.setattr(
        "opamp_consumer.custom_handlers.chatops_command.httpx.post",
        lambda *_args, **_kwargs: type("Response", (), {"status_code": 500, "text": "failed"})(),
    )
    instance = client.OpAMPClient("http://localhost")
    instance.config.allow_custom_capabilities = True
    instance.config.allow_custom_responses = True
    capability = ChatOpsCommand().get_fqdn()
    instance._custom_handler_lookup = {capability: ChatOpsCommand}
    instance.handle_custom_capabilities(opamp_pb2.CustomCapabilities(capabilities=[capability]))
    message = opamp_pb2.CustomMessage(
        capability=capability, type="request", data=b'{"action":"run","tag":"events"}'
    )
    instance.handle_custom_message(message)
    result = instance._custom_result_queue.peek()
    assert result is not None
    assert result.capability == capability
    assert result.type == "failure"
    result_data = json.loads(result.data)
    assert result_data[COMMAND_RECEIVED_KEY] == {
        PAYLOAD_ACTION_KEY: "run", CHATOPS_TAG_KEY: "events"
    }
    assert isinstance(result_data[COMMAND_EXECUTED_DTG_KEY], int)
    assert result_data[COMMAND_RESULT_KEY][HTTP_CODE_KEY] == "500"


def test_successful_handler_builds_empty_result_response(monkeypatch) -> None:
    """An allowed command still reports its execution when its action returns None."""
    from opamp_consumer.custom_handlers.chatops_command import ChatOpsCommand

    monkeypatch.setattr(
        "opamp_consumer.custom_handlers.chatops_command.httpx.post",
        lambda *_args, **_kwargs: type("Response", (), {"status_code": 200, "text": "ok"})(),
    )
    instance = client.OpAMPClient("http://localhost")
    instance.config.allow_custom_capabilities = True
    instance.config.allow_custom_responses = True
    capability = ChatOpsCommand().get_fqdn()
    instance._custom_handler_lookup = {capability: ChatOpsCommand}
    instance.handle_custom_capabilities(
        opamp_pb2.CustomCapabilities(capabilities=[capability])
    )
    instance.handle_custom_message(
        opamp_pb2.CustomMessage(capability=capability, type="request", data=b'{}')
    )
    result = instance._custom_result_queue.peek()
    assert result is not None
    assert result.type == "result"
    result_data = json.loads(result.data)
    assert result_data[COMMAND_RECEIVED_KEY] == {}
    assert isinstance(result_data[COMMAND_EXECUTED_DTG_KEY], int)
    assert result_data[COMMAND_RESULT_KEY] == {}


def test_handler_can_override_command_result_object() -> None:
    """A command can customize its result without rebuilding the response envelope."""
    class OverrideHandler(_ScanHandler):
        """Produce a command-specific result object for this test."""

        def execute_action(self, action: str, opamp_client) -> dict[str, object]:
            """Return action data for the shared response builder.

            Args:
                action: Name decoded from the inbound command.
                opamp_client: Client that received the custom command.
            """
            return {OVERRIDE_RESULT_KEY: False}

        def build_command_result(self, action_result) -> dict[str, object]:
            """Override only the result section of the response.

            Args:
                action_result: Data returned by execute_action.
            """
            return {OVERRIDE_RESULT_KEY: True}

    instance = client.OpAMPClient("http://localhost")
    instance.config.allow_custom_capabilities = True
    instance.config.allow_custom_responses = True
    instance._custom_handler_lookup = {CAPABILITY: OverrideHandler}
    instance.handle_custom_capabilities(
        opamp_pb2.CustomCapabilities(capabilities=[CAPABILITY])
    )
    instance.handle_custom_message(
        opamp_pb2.CustomMessage(capability=CAPABILITY, type="request", data=b'{}')
    )
    response_data = json.loads(instance._custom_result_queue.peek().data)
    assert response_data[COMMAND_RESULT_KEY] == {OVERRIDE_RESULT_KEY: True}


def test_command_execution_timestamp_uses_unix_milliseconds(monkeypatch) -> None:
    """The base handler reports completion time with millisecond precision."""
    monkeypatch.setattr(
        "opamp_consumer.custom_handlers.handler_interface.time.time_ns",
        lambda: EXECUTED_AT_NANOSECONDS,
    )
    assert _ScanHandler().build_command_executed_dtg() == EXECUTED_AT_MILLISECONDS


def test_non_object_command_body_yields_empty_received_object() -> None:
    """Malformed and non-object inbound JSON retain the required object shape."""
    handler = _ScanHandler()
    handler.set_custom_message_handler(
        opamp_pb2.CustomMessage(capability=CAPABILITY, data=b"not-json")
    )
    assert handler.build_command_received() == {}
    handler.set_custom_message_handler(
        opamp_pb2.CustomMessage(capability=CAPABILITY, data=b"[1, 2]")
    )
    assert handler.build_command_received() == {}


def test_server_capability_agreement_blocks_unadvertised_requests() -> None:
    """A provider cannot request a capability it has not declared."""
    instance = client.OpAMPClient("http://localhost")
    instance.config.allow_custom_capabilities = True
    instance._custom_handler_lookup = {CAPABILITY: _ScanHandler}
    instance.handle_custom_capabilities(opamp_pb2.CustomCapabilities())
    with pytest.raises(AgentException, match="did not advertise"):
        instance.handle_custom_message(opamp_pb2.CustomMessage(
            capability=CAPABILITY, type="request", data=b"{}"
        ))


@pytest.mark.parametrize(
    (
        "custom_capabilities_enabled",
        "consumer_enabled",
        "server_advertised",
        "handler_enabled",
        "expected_response",
    ),
    [
        (False, True, True, True, False),
        (True, False, True, True, False),
        (True, True, False, True, False),
        (True, True, True, False, False),
        (True, True, True, True, True),
    ],
)
def test_custom_response_requires_all_parties(
    custom_capabilities_enabled: bool,
    consumer_enabled: bool,
    server_advertised: bool,
    handler_enabled: bool,
    expected_response: bool,
) -> None:
    """Only a configured consumer, capable handler, and agreeing server send results."""
    instance = client.OpAMPClient("http://localhost")
    instance.config.allow_custom_capabilities = custom_capabilities_enabled
    instance.config.allow_custom_responses = consumer_enabled
    if server_advertised:
        instance.handle_custom_capabilities(
            opamp_pb2.CustomCapabilities(capabilities=[CAPABILITY])
        )
    handler = _ScanHandler()
    handler.supports_response = handler_enabled
    instance._accept_custom_handler_result(
        handler,
        opamp_pb2.CustomMessage(capability=CAPABILITY, type="result", data=b"done"),
    )
    assert (instance._custom_result_queue.peek() is not None) is expected_response


def test_custom_response_rejects_handler_capability_mismatch() -> None:
    """A handler cannot put a result for a different capability on the wire."""
    instance = client.OpAMPClient("http://localhost")
    instance.config.allow_custom_capabilities = True
    instance.config.allow_custom_responses = True
    instance.handle_custom_capabilities(
        opamp_pb2.CustomCapabilities(capabilities=[CAPABILITY, "org.example.other"])
    )
    instance._accept_custom_handler_result(
        _ScanHandler(),
        opamp_pb2.CustomMessage(capability="org.example.other", type="result"),
    )
    assert instance._custom_result_queue.peek() is None


def test_websocket_completion_sends_ready_results_in_order() -> None:
    """Completed results wake an immediate exchange and drain in queue order."""
    async def scenario() -> None:
        instance = client.OpAMPClient("http://localhost")
        instance.config.transport = "websocket"
        instance.config.allow_custom_capabilities = True
        instance.config.allow_custom_responses = True
        instance.handle_custom_capabilities(
            opamp_pb2.CustomCapabilities(capabilities=[CAPABILITY])
        )
        observed: list[bytes] = []

        async def send_websocket(message: opamp_pb2.AgentToServer) -> opamp_pb2.ServerToAgent:
            observed.append(message.custom_message.data)
            return opamp_pb2.ServerToAgent(instance_uid=instance.data.uid_instance)

        instance.send_websocket = send_websocket
        instance._accept_custom_handler_result(_ScanHandler(), opamp_pb2.CustomMessage(
            capability=CAPABILITY, type="result", data=b"first"
        ))
        instance._accept_custom_handler_result(_ScanHandler(), opamp_pb2.CustomMessage(
            capability=CAPABILITY, type="result", data=b"second"
        ))
        await instance._custom_result_send_task
        assert observed == [b"first", b"second"]
        assert instance._custom_result_queue.peek() is None

    asyncio.run(scenario())
