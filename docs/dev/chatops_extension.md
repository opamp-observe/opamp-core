<!-- Copyright 2026 opamp.info; SPDX-License-Identifier: Apache-2.0 -->

# ChatOps extension in core

ChatOps remains bundled with OpAMP core. The provider and consumer distributions register it through the same Python entry-point groups used by independently installed custom commands. The ChatOps capability is part of the core project's concept of AI assisted operations: an operator or an AI assisted workflow can select an operation through the provider's command interface, and the consumer forwards its configured payload to a local ChatOps HTTP input.

The provider implementation is `provider/src/opamp_provider/command_implementations/command_chatops.py`. Its entry-point factory is in `provider/src/opamp_provider/builtin_custom_commands.py`; it registers operation `chatopcommand` and capability `org.mp3monster.opamp_provider.chatopcommand`. The consumer entry point loads `consumer/src/opamp_consumer/custom_handlers/chatops_command.py`; the handler posts to the trusted local `chat_ops_port` using the optional `tag` and `attributes` parameters. Core still owns capability advertisement, queueing, response gating, and transport. The [external extension template](https://github.com/opamp-observe/opamp-custom-command-null/blob/main/docs/template.md) documents independently installable custom commands.
