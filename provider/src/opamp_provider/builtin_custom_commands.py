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

"""Entry-point factories for bundled provider custom commands."""

from opamp_provider.command_implementations.command_chatops import ChatOpCommand
from opamp_provider.command_implementations.command_shutdown_agent import CommandShutdownAgent
from opamp_provider.custom_commands import LegacyCustomCommandAdapter


def create_chatops_command() -> LegacyCustomCommandAdapter:
    """Expose ChatOps through the installed custom-command contract."""
    return LegacyCustomCommandAdapter(ChatOpCommand, preserve_legacy_pair_routing=True)


def create_shutdown_command() -> LegacyCustomCommandAdapter:
    """Expose agent shutdown through the installed custom-command contract."""
    return LegacyCustomCommandAdapter(CommandShutdownAgent, preserve_legacy_pair_routing=True)
