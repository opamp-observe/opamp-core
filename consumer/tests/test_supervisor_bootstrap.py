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

"""Tests for the common Fluent Bit and Fluentd startup sequence."""

from __future__ import annotations

import argparse
import logging
from typing import Any

import pytest

import opamp_consumer.client_bootstrap as client_bootstrap
import opamp_consumer.fluentbit.client as fluentbit_client
import opamp_consumer.fluentd.client as fluentd_client
from opamp_consumer.config import ConsumerConfig


@pytest.mark.parametrize(
    ("agent_module", "client_attribute", "loader_attribute", "service_type"),
    [
        (fluentbit_client, "OpAMPClient", "load_agent_config", "fluentbit"),
        (fluentd_client, "FluentdOpAMPClient", "load_fluentd_config", "fluentd"),
    ],
)
def test_supervisor_main_launches_agent_with_loaded_status_port(
    monkeypatch: pytest.MonkeyPatch,
    agent_module: Any,
    client_attribute: str,
    loader_attribute: str,
    service_type: str,
) -> None:
    """Both entrypoints should load agent settings before launch and version polling."""
    status_port = 24444
    config = ConsumerConfig(
        server_url="http://localhost:8080",
        agent_config_path="agent.conf",
        service_type=service_type,
        client_status_port=None,
    )
    events: list[object] = []

    class _Parser:
        """Provide CLI arguments without reading the process command line."""

        def parse_args(self) -> argparse.Namespace:
            """Return arguments for the shared bootstrap."""
            return argparse.Namespace(config_path="consumer.json")

    class _Client:
        """Record process lifecycle calls made by the shared bootstrap."""

        def __init__(self, server_url: str, runtime_config: ConsumerConfig) -> None:
            """Record the URL and config used to construct the client."""
            events.append(("construct", server_url, runtime_config))

        def launch_agent_process(self) -> bool:
            """Record the launch request after agent config parsing."""
            events.append("launch")
            return True

        def add_agent_version(self, port: int) -> None:
            """Record the local port used for version discovery."""
            events.append(("version", port))

        async def _heartbeat_loop(self, port: int) -> None:
            """Record the local port used for heartbeat polling."""
            events.append(("heartbeat", port))

        def terminate_agent_process(self) -> None:
            """Record process termination after the send and heartbeat cycles."""
            events.append("terminate")

    def _load_agent_config(runtime_config: ConsumerConfig) -> ConsumerConfig:
        """Simulate agent-specific parsing of the local status port."""
        events.append("load")
        runtime_config.client_status_port = str(status_port)
        return runtime_config

    async def _run_client(_client: _Client) -> None:
        """Record the initial OpAMP send cycle."""
        events.append("send")

    monkeypatch.setattr(client_bootstrap, "build_common_cli_parser", lambda: _Parser())
    monkeypatch.setattr(client_bootstrap, "maybe_print_cli_config", lambda *, args: False)
    monkeypatch.setattr(client_bootstrap, "load_config_from_cli_args", lambda args: config)
    monkeypatch.setattr(
        client_bootstrap,
        "configure_logging_for_config",
        lambda runtime_config: logging.getLogger("supervisor-bootstrap-test"),
    )
    monkeypatch.setattr(
        client_bootstrap,
        "log_runtime_config_path",
        lambda **kwargs: "consumer.json",
    )
    monkeypatch.setattr(client_bootstrap, "log_consumer_startup_banner", lambda **kwargs: None)
    monkeypatch.setattr(client_bootstrap, "maybe_print_config_help", lambda **kwargs: False)
    monkeypatch.setattr(
        client_bootstrap,
        "configure_observability_for_config",
        lambda **kwargs: events.append(("observability", kwargs["default_service_name"])),
    )
    monkeypatch.setattr(client_bootstrap, "run_client", _run_client)
    monkeypatch.setattr(agent_module, loader_attribute, _load_agent_config)
    monkeypatch.setattr(agent_module, client_attribute, _Client)

    agent_module.main()

    assert events == [
        "load",
        ("observability", f"opamp-consumer-{service_type}"),
        ("construct", config.server_url, config),
        "launch",
        ("version", status_port),
        "send",
        ("heartbeat", status_port),
        "terminate",
    ]
