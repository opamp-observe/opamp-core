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

"""Verify provider wire-message JSONL logging and size rotation."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from datetime import datetime

import pytest

from opamp_provider import auth as provider_auth
from opamp_provider import config as provider_config
from opamp_provider import server as provider_server
from opamp_provider.app import app
from opamp_provider.message_log import (
    DIRECTION_AGENT_TO_SERVER,
    DIRECTION_SERVER_TO_AGENT,
    configure_message_log,
    record_message,
)
from opamp_provider.proto import opamp_pb2
from opamp_provider.transport import decode_message, encode_message

MESSAGE_LOG_CONFIG_KEY = "opamp_message_log"
PROVIDER_CONFIG_KEY = "provider"
MESSAGE_LOG_ENABLED_KEY = "enabled"
MESSAGE_LOG_FILE_PATH_KEY = "file_path"
MESSAGE_LOG_MAX_BYTES_KEY = "max_bytes"
MESSAGE_LOG_BACKUP_COUNT_KEY = "backup_count"
MESSAGE_LOG_TIMESTAMP_KEY = "timestamp"
MESSAGE_LOG_DIRECTION_KEY = "direction"
MESSAGE_LOG_PAYLOAD_KEY = "payload"


@pytest.fixture(autouse=True)
def reset_message_log() -> None:
    """Close the dedicated handler after each test to avoid cross-test writes."""
    configure_message_log(provider_config.ProviderMessageLogConfig())
    yield
    configure_message_log(provider_config.ProviderMessageLogConfig())


def _write_config(tmp_path, options: dict[str, object]) -> None:
    """Write a provider config with requested message-log options."""
    (tmp_path / "opamp.json").write_text(
        json.dumps({PROVIDER_CONFIG_KEY: {MESSAGE_LOG_CONFIG_KEY: options}}),
        encoding="utf-8",
    )


def test_message_log_defaults_off_and_resolves_relative_path(tmp_path, monkeypatch) -> None:
    """Keep logging disabled by default and anchor relative files at the config."""
    _write_config(tmp_path, {})
    monkeypatch.setenv(provider_config.ENV_OPAMP_CONFIG_PATH, str(tmp_path / "opamp.json"))
    default = provider_config.load_config().opamp_message_log
    assert default.enabled is False
    assert default.file_path == str((tmp_path / "logs" / "opamp-messages.jsonl").resolve())

    _write_config(tmp_path, {
        MESSAGE_LOG_ENABLED_KEY: True,
        MESSAGE_LOG_FILE_PATH_KEY: "wire/exchange.jsonl",
        MESSAGE_LOG_MAX_BYTES_KEY: 512,
        MESSAGE_LOG_BACKUP_COUNT_KEY: 2,
    })
    configured = provider_config.load_config_with_overrides(
        config_path=tmp_path / "opamp.json", log_level=None
    ).opamp_message_log
    assert configured.enabled is True
    assert configured.file_path == str((tmp_path / "wire" / "exchange.jsonl").resolve())
    assert configured.max_bytes == 512
    assert configured.backup_count == 2


def test_message_log_environment_overrides_and_validates_rotation(tmp_path, monkeypatch) -> None:
    """Environment values take precedence and invalid rotation values fail early."""
    _write_config(tmp_path, {MESSAGE_LOG_ENABLED_KEY: False})
    monkeypatch.setenv(provider_config.ENV_OPAMP_CONFIG_PATH, str(tmp_path / "opamp.json"))
    monkeypatch.setenv(provider_config.ENV_MESSAGE_LOG_ENABLED, "true")
    monkeypatch.setenv(provider_config.ENV_MESSAGE_LOG_FILE_PATH, "env/messages.jsonl")
    monkeypatch.setenv(provider_config.ENV_MESSAGE_LOG_MAX_BYTES, "256")
    monkeypatch.setenv(provider_config.ENV_MESSAGE_LOG_BACKUP_COUNT, "3")
    configured = provider_config.load_config().opamp_message_log
    assert configured.enabled is True
    assert configured.file_path == str((tmp_path / "env" / "messages.jsonl").resolve())
    assert configured.max_bytes == 256
    assert configured.backup_count == 3

    monkeypatch.setenv(provider_config.ENV_MESSAGE_LOG_BACKUP_COUNT, "0")
    with pytest.raises(ValueError, match="rotation values must be positive"):
        provider_config.load_config()
    monkeypatch.setenv(provider_config.ENV_MESSAGE_LOG_BACKUP_COUNT, "3")
    monkeypatch.setenv(provider_config.ENV_MESSAGE_LOG_ENABLED, "maybe")
    with pytest.raises(ValueError, match="enabled must be boolean"):
        provider_config.load_config()


def test_message_log_survives_provider_settings_update(tmp_path, monkeypatch) -> None:
    """Global-settings updates preserve the independent message-log config."""
    _write_config(tmp_path, {MESSAGE_LOG_ENABLED_KEY: True})
    monkeypatch.setenv(provider_config.ENV_OPAMP_CONFIG_PATH, str(tmp_path / "opamp.json"))
    previous_config = provider_config.CONFIG
    try:
        provider_config.set_config(provider_config.load_config())
        updated = provider_config.update_default_heartbeat_frequency(
            default_heartbeat_frequency=15
        )
        assert updated.opamp_message_log.enabled is True
        assert updated.opamp_message_log.file_path == str(
            (tmp_path / "logs" / "opamp-messages.jsonl").resolve()
        )
    finally:
        provider_config.set_config(previous_config)


def test_provider_startup_applies_message_log_config(monkeypatch) -> None:
    """Pass the loaded opt-in settings to the dedicated file handler at startup."""
    configured = replace(
        provider_config.CONFIG,
        opamp_message_log=provider_config.ProviderMessageLogConfig(
            enabled=True, file_path="example.jsonl"
        ),
    )
    observed: list[provider_config.ProviderMessageLogConfig] = []
    monkeypatch.setattr(sys, "argv", ["opamp-provider"])
    monkeypatch.setattr(
        provider_server, "_load_provider_runtime_config", lambda *_args, **_kwargs: configured
    )
    monkeypatch.setattr(provider_server, "_configure_logging", lambda _level: None)
    monkeypatch.setattr(provider_server, "_initialize_provider_runtime", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(provider_server, "_apply_restore_option", lambda **_kwargs: None)
    monkeypatch.setattr(provider_server, "_set_diagnostic_mode", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(provider_server, "attach_observability", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(provider_server, "configure_message_log", observed.append)
    monkeypatch.setattr(provider_server.app, "run", lambda **_kwargs: None)
    provider_server.main()
    assert observed == [configured.opamp_message_log]


def test_message_log_rotates_complete_json_lines(tmp_path) -> None:
    """Retain configured backups and keep every stored entry parseable."""
    path = tmp_path / "messages.jsonl"
    configure_message_log(provider_config.ProviderMessageLogConfig(
        enabled=True, file_path=str(path), max_bytes=190, backup_count=2,
    ))
    message = opamp_pb2.AgentToServer(instance_uid=b"1234567890123456", sequence_num=1)
    message.custom_message.CopyFrom(opamp_pb2.CustomMessage(
        capability="org.example.test", type="result", data=b'{"ok":true}'
    ))
    for _ in range(5):
        record_message(DIRECTION_AGENT_TO_SERVER, message)

    files = [path, path.with_name("messages.jsonl.1"), path.with_name("messages.jsonl.2")]
    assert all(file.is_file() for file in files)
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            assert datetime.fromisoformat(entry[MESSAGE_LOG_TIMESTAMP_KEY])
            assert entry[MESSAGE_LOG_DIRECTION_KEY] == DIRECTION_AGENT_TO_SERVER
            assert entry[MESSAGE_LOG_PAYLOAD_KEY]["sequence_num"] == "1"
            assert entry[MESSAGE_LOG_PAYLOAD_KEY]["custom_message"]["data"] == (
                "eyJvayI6dHJ1ZX0="
            )


def test_disabled_message_log_writes_no_file_and_rejects_bad_direction(tmp_path) -> None:
    """A disabled journal is inert and an enabled journal validates direction."""
    path = tmp_path / "disabled.jsonl"
    message = opamp_pb2.AgentToServer(sequence_num=1)
    record_message(DIRECTION_AGENT_TO_SERVER, message)
    assert not path.exists()
    configure_message_log(provider_config.ProviderMessageLogConfig(
        enabled=True, file_path=str(path), max_bytes=1000, backup_count=1,
    ))
    with pytest.raises(ValueError, match="unsupported OpAMP message direction"):
        record_message("unknown", message)
    assert path.read_text(encoding="utf-8") == ""


@pytest.mark.asyncio
async def test_http_and_websocket_messages_use_separate_jsonl(tmp_path) -> None:
    """Record both sides of normal HTTP and WebSocket OpAMP exchanges."""
    path = tmp_path / "wire.jsonl"
    configure_message_log(provider_config.ProviderMessageLogConfig(
        enabled=True, file_path=str(path), max_bytes=10000, backup_count=2,
    ))
    http_message = opamp_pb2.AgentToServer(
        instance_uid=bytes.fromhex("000000000000000000000000000000e1"), sequence_num=1
    )
    websocket_message = opamp_pb2.AgentToServer(
        instance_uid=bytes.fromhex("000000000000000000000000000000e2"), sequence_num=1
    )
    async with app.test_client() as client:
        http_response = await client.post(
            "/v1/opamp", data=http_message.SerializeToString()
        )
        assert http_response.status_code == 200
        async with client.websocket("/v1/opamp") as websocket_client:
            await websocket_client.send(encode_message(websocket_message.SerializeToString()))
            header, response_payload = decode_message(await websocket_client.receive())
            assert header == 0
            assert response_payload

    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [entry[MESSAGE_LOG_DIRECTION_KEY] for entry in entries] == [
        DIRECTION_AGENT_TO_SERVER,
        DIRECTION_SERVER_TO_AGENT,
        DIRECTION_AGENT_TO_SERVER,
        DIRECTION_SERVER_TO_AGENT,
    ]
    assert all(isinstance(entry[MESSAGE_LOG_PAYLOAD_KEY], dict) for entry in entries)
    assert entries[0][MESSAGE_LOG_PAYLOAD_KEY]["instance_uid"]
    assert entries[2][MESSAGE_LOG_PAYLOAD_KEY]["instance_uid"]


@pytest.mark.asyncio
async def test_http_failure_and_websocket_auth_error_are_logged(tmp_path) -> None:
    """Include protobuf error replies even when no inbound message can be accepted."""
    path = tmp_path / "errors.jsonl"
    configure_message_log(provider_config.ProviderMessageLogConfig(
        enabled=True, file_path=str(path), max_bytes=10000, backup_count=1,
    ))
    previous_config = provider_config.CONFIG
    try:
        provider_config.set_config(replace(
            previous_config,
            opamp_use_authorization=provider_config.OPAMP_USE_AUTHORIZATION_NONE,
        ))
        async with app.test_client() as client:
            response = await client.post("/v1/opamp", data=b"\x80")
            assert response.status_code == 500
            provider_config.set_config(replace(
                previous_config,
                opamp_use_authorization=provider_config.OPAMP_USE_AUTHORIZATION_CONFIG_TOKEN,
            ))
            provider_auth.reload_auth_settings()
            async with client.websocket("/v1/opamp") as websocket_client:
                header, payload = decode_message(await websocket_client.receive())
                assert header == 0
                response_message = opamp_pb2.ServerToAgent()
                response_message.ParseFromString(payload)
                assert response_message.HasField("error_response")
    finally:
        provider_config.set_config(previous_config)
        provider_auth.reload_auth_settings()

    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [entry[MESSAGE_LOG_DIRECTION_KEY] for entry in entries] == [
        DIRECTION_SERVER_TO_AGENT, DIRECTION_SERVER_TO_AGENT,
    ]
    assert all("error_response" in entry[MESSAGE_LOG_PAYLOAD_KEY] for entry in entries)
