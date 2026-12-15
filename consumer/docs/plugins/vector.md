# Vector Consumer Plugin

The Vector plugin lets `opamp-consumer` supervise a Vector process and report it through OpAMP.
For the built-in implementation capability matrix, see
[docs/consumer_implementations.md](../../../docs/consumer_implementations.md).

## Consumer Configuration

```json
{
  "consumer": {
    "server_url": "http://localhost:8080",
    "transport": "http",
    "agent_config_path": "docs/vector-self-monitor/vector-self-monitor.yaml",
    "agent_additional_params": [],
    "heartbeat_frequency": 5,
    "service_type": "vector",
    "service_name": "Vector",
    "service_namespace": "VectorNS"
  }
}
```

The plugin defaults to `vector` from `PATH`, `127.0.0.1:8686` for the health API, and a 5 second status timeout. It also derives the Vector status port from `api.address` in the Vector YAML file. Add a `consumer.vector` block only when you need to override those plugin defaults.

For installations under a shared agent directory, set `OPAMP_AGENT_BASE_PATH`
and configure `consumer.vector.executable_path` as
`"${OPAMP_AGENT_BASE_PATH}/vector/bin/vector.exe"` (or use `%OPAMP_AGENT_BASE_PATH%`
on Windows). The referenced variable must be set before the consumer starts.
`OPAMP_VECTOR_EXECUTABLE_PATH` still overrides the JSON path.

## Runtime Behavior

- Starts Vector with the configured executable and `--config <agent_config_path>`.
- Polls Vector health at `/health`.
- Reports service type `Vector` to the provider UI.
- Supports remote-config and effective-config capabilities through the shared consumer file handling.
