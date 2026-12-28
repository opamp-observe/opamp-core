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

"""Discovery utilities for custom handler implementations."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import inspect
import logging
import pathlib
import types
import uuid
from typing import TYPE_CHECKING

from opamp_consumer.custom_handlers.handler_interface import (
    CustomMessageHandlerInterface,
)

HANDLER_ENTRY_POINT_GROUP = "opamp_consumer.custom_handlers"

if TYPE_CHECKING:
    from opamp_consumer.abstract_client import OpAMPClientData


def resolve_handler_folder(
    requested_folder: str | pathlib.Path,
    fallback_folder: str | pathlib.Path,
) -> pathlib.Path:
    """Return an existing agent-specific folder or the shared fallback folder.

    Args:
        requested_folder: Agent-specific custom handler directory.
        fallback_folder: Shared built-in custom handler directory.

    Returns:
        The requested folder when it exists, otherwise the fallback folder.
    """
    requested_path = pathlib.Path(requested_folder)
    if requested_path.is_dir():
        return requested_path
    fallback_path = pathlib.Path(fallback_folder)
    logging.getLogger(__name__).debug(
        "custom handler folder %s is unavailable; using shared handlers from %s",
        requested_path,
        fallback_path,
    )
    return fallback_path


def _load_module_from_path(path: pathlib.Path) -> types.ModuleType | None:
    """Dynamically import a handler module from disk and return it when load succeeds.

    Args:
        path: Filesystem path to a Python module file.

    Returns:
        Imported module object, or None when module loading fails.
    """
    logger = logging.getLogger(__name__)
    module_name = f"opamp_custom_{path.stem}_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        logger.warning(
            "Custom handler module skipped; loader unavailable for path=%s",
            path,
        )
        return None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as err:
        logger.warning(
            "Custom handler module import failed path=%s error=%s",
            path,
            err,
        )
        return None
    return module


def _discover_handler_classes(
    folder: pathlib.Path,
) -> list[type[CustomMessageHandlerInterface]]:
    """Discover concrete custom-handler classes from Python modules in a folder.

    Args:
        folder: Directory containing candidate handler Python files.

    Returns:
        List of handler class types discovered under the folder.
    """
    logger = logging.getLogger(__name__)
    classes: list[type[CustomMessageHandlerInterface]] = []
    for path in folder.glob("*.py"):
        if path.name.startswith("__"):
            continue
        module = _load_module_from_path(path)
        if module is None:
            continue
        for member_name, member_class in inspect.getmembers(module, inspect.isclass):
            logger.debug(
                "inspecting custom handler member name=%s class=%s",
                member_name,
                member_class.__name__,
            )
            if not issubclass(member_class, CustomMessageHandlerInterface):
                continue
            if member_class is CustomMessageHandlerInterface:
                continue
            # Entry-point handlers must not also claim the same capability via the folder.
            if getattr(member_class, "entry_point_managed", False):
                continue
            classes.append(member_class)
    return classes


def _installed_handler_classes() -> list[type[CustomMessageHandlerInterface]]:
    """Load handler classes supplied by separately installed distributions."""
    classes: list[type[CustomMessageHandlerInterface]] = []
    entry_points = importlib.metadata.entry_points().select(group=HANDLER_ENTRY_POINT_GROUP)
    for entry_point in sorted(entry_points, key=lambda item: (item.name, item.value)):
        candidate = entry_point.load()
        if not inspect.isclass(candidate) or not issubclass(
            candidate, CustomMessageHandlerInterface
        ):
            raise TypeError(f"Invalid custom handler entry point: {entry_point.name}")
        if inspect.isabstract(candidate):
            raise TypeError(f"Abstract custom handler entry point: {entry_point.name}")
        classes.append(candidate)
    return classes


def discover_handlers(
    folder: str | pathlib.Path,
    client_data: OpAMPClientData | None = None,
    allow_custom_capabilities: bool = False,
) -> dict[str, str]:
    """Return a map of fqdn -> class name for handlers in a folder."""
    registry: dict[str, str] = {}
    for fqdn, cls in build_factory_lookup(
        folder,
        client_data=client_data,
        allow_custom_capabilities=allow_custom_capabilities,
    ).items():
        registry[fqdn] = cls.__name__
    return registry


def build_factory_lookup(
    folder: str | pathlib.Path,
    client_data: OpAMPClientData | None = None,
    allow_custom_capabilities: bool = False,
) -> dict[str, type[CustomMessageHandlerInterface]]:
    """Build and return the custom message handler factory lookup."""
    logger = logging.getLogger(__name__)
    if not allow_custom_capabilities:
        logger.info(
            "Custom capabilities disabled by config; handler registry discovery skipped"
        )
        return {}
    folder_path = pathlib.Path(folder)
    lookup: dict[str, type[CustomMessageHandlerInterface]] = {}
    folder_classes = _discover_handler_classes(folder_path) if folder_path.exists() else []
    for cls in [*folder_classes, *_installed_handler_classes()]:
        try:
            instance = cls()
            if client_data is not None:
                instance.set_client_data(client_data)
            capability = instance.get_reverse_fqdn().strip()
            if not capability or capability in lookup:
                raise ValueError(f"Duplicate or empty custom handler capability: {capability}")
            lookup[capability] = cls
        except ValueError:
            raise
        except Exception as err:
            logger.warning(
                "Custom handler class initialization failed class=%s error=%s",
                getattr(cls, "__name__", str(cls)),
                err,
            )
            continue
    if lookup:
        logger.info(
            "Custom capabilities available: %s",
            ", ".join(sorted(lookup.keys())),
        )
    else:
        logger.info("Custom capabilities available: none")
    return lookup


def create_handler(
    fqdn: str,
    folder: str | pathlib.Path,
    client_data: OpAMPClientData | None = None,
    factory_lookup: dict[str, type[CustomMessageHandlerInterface]] | None = None,
    allow_custom_capabilities: bool = False,
) -> CustomMessageHandlerInterface | None:
    """Create a handler instance by fqdn from a folder of handlers."""
    lookup = factory_lookup or build_factory_lookup(
        folder,
        client_data=client_data,
        allow_custom_capabilities=allow_custom_capabilities,
    )
    cls = lookup.get(fqdn)
    if cls is None:
        return None
    try:
        instance = cls()
        if client_data is not None:
            instance.set_client_data(client_data)
        return instance
    except Exception as err:
        logging.getLogger(__name__).error(
            "Error with custom handlers - create handler - %s", err
        )
        return None
    return None
