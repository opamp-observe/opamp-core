# Copyright 2026 opamp.info
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Shared package release and Git provenance metadata helpers."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path

COMPONENT_SERVER = "server"
COMPONENT_BROKER = "broker"
COMPONENT_CONSUMER = "consumer"
COMPONENT_CONSUMER_SIM = "consumer-sim"
KEY_PROJECT = "project"
KEY_VERSION = "version"
KEY_COMPONENT = "component"
KEY_GIT_LABEL = "git_label"
KEY_EFFECTIVE_LABEL = "effective_label"
KEY_GIT_COMMIT = "git_commit"
KEY_GIT_COMMIT_DATE = "git_commit_date"
KEY_GIT_COMMIT_DATE_FRIENDLY = "git_commit_date_friendly"
KEY_GENERATED_AT_UTC = "generated_at_utc"
COMPONENT_VERSION_TARGETS: dict[str, str] = {
    COMPONENT_SERVER: "provider/src/opamp_provider/version.json",
    COMPONENT_BROKER: "agent_broker/opamp_broker/version.json",
    COMPONENT_CONSUMER: "consumer/src/opamp_consumer/version.json",
    COMPONENT_CONSUMER_SIM: "consumer-sim/version.json",
}
COMPONENT_PACKAGE_METADATA_PATHS: dict[str, str] = {
    COMPONENT_SERVER: "provider/pyproject.toml",
    COMPONENT_BROKER: "agent_broker/pyproject.toml",
    COMPONENT_CONSUMER: "consumer/pyproject.toml",
    COMPONENT_CONSUMER_SIM: "consumer-sim/pyproject.toml",
}
SECONDARY_COMPONENT_VERSION_TARGETS: dict[str, tuple[str, ...]] = {
    COMPONENT_CONSUMER_SIM: ("consumer-sim/src/opamp_consumer_sim/version.json",),
}
UNKNOWN_VALUE = "unknown"
SEMVER_LABEL_PATTERN = re.compile(
    r"^(?P<prefix>v?)"
    r"(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<prerelease>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+(?P<build>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
MAJOR_MINOR_LABEL_PATTERN = re.compile(
    r"^(?P<prefix>v?)"
    r"(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)$"
)


def _run_git_command(repo_root: Path, args: list[str]) -> str | None:
    """Return git command output or ``None`` when unavailable."""
    try:
        output = subprocess.check_output(
            ["git", *args],
            cwd=str(repo_root),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return output or None


def _resolve_git_commit(repo_root: Path) -> str:
    commit = _run_git_command(repo_root, ["rev-parse", "--short=12", "HEAD"])
    return commit or UNKNOWN_VALUE


def _resolve_git_commit_date(repo_root: Path) -> str:
    commit_date = _run_git_command(repo_root, ["show", "-s", "--format=%cI", "HEAD"])
    if commit_date:
        return commit_date
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _resolve_latest_git_label(repo_root: Path) -> str:
    label = _run_git_command(repo_root, ["describe", "--tags", "--abbrev=0"])
    return str(label or "").strip()


def _increment_patch_semver_label(label: str, *, patch_delta: int = 1) -> str | None:
    safe_patch_delta = max(1, int(patch_delta))
    candidate = str(label or "").strip()
    if not candidate:
        return None
    match = SEMVER_LABEL_PATTERN.fullmatch(candidate)
    if match is not None:
        prefix = str(match.group("prefix") or "")
        major = int(match.group("major"))
        minor = int(match.group("minor"))
        patch = int(match.group("patch")) + safe_patch_delta
        return f"{prefix}{major}.{minor}.{patch}"
    major_minor_match = MAJOR_MINOR_LABEL_PATTERN.fullmatch(candidate)
    if major_minor_match is not None:
        prefix = str(major_minor_match.group("prefix") or "")
        major = int(major_minor_match.group("major"))
        minor = int(major_minor_match.group("minor"))
        return f"{prefix}{major}.{minor}.{safe_patch_delta}"
    return None


def _resolve_commits_since_label(repo_root: Path, label: str) -> int:
    candidate = str(label or "").strip()
    if not candidate:
        return 0
    commits_since = _run_git_command(repo_root, ["rev-list", "--count", f"{candidate}..HEAD"])
    if commits_since is None:
        return 0
    try:
        return max(0, int(commits_since))
    except ValueError:
        return 0


def _resolve_effective_label(
    label: str,
    *,
    commits_since_label: int = 0,
    package_version: str | None = None,
) -> str:
    """Use the package release version, retaining tag-based labels for legacy callers.

    Args:
        label: Latest reachable Git tag.
        commits_since_label: Commit distance used by legacy tag-based labels.
        package_version: Component package version, when available.
    """
    if package_version:
        return package_version
    patch_delta = max(0, int(commits_since_label)) + 1
    bumped = _increment_patch_semver_label(label, patch_delta=patch_delta)
    if bumped is not None:
        return bumped
    return str(label or "").strip()


def _read_package_version(repo_root: Path, component: str) -> str:
    """Read one component's release version from its package metadata.

    Args:
        repo_root: Root containing the component packages.
        component: Component key from the version target mapping.
    """
    metadata_path = repo_root / COMPONENT_PACKAGE_METADATA_PATHS[component]
    metadata = tomllib.loads(metadata_path.read_text(encoding="utf-8"))
    project = metadata.get(KEY_PROJECT)
    if not isinstance(project, dict):
        raise ValueError(f"package metadata has no project section: {metadata_path}")
    package_version = str(project.get(KEY_VERSION) or "").strip()
    if not package_version:
        raise ValueError(f"package metadata has no version: {metadata_path}")
    return package_version


def _parse_iso_datetime(value: str) -> datetime | None:
    candidate = str(value).strip()
    if not candidate:
        return None
    normalized = candidate.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _friendly_datetime_text(iso_value: str) -> str:
    parsed = _parse_iso_datetime(iso_value)
    if parsed is None:
        return str(iso_value)
    offset = parsed.strftime("%z")
    offset = f"{offset[:3]}:{offset[3:]}" if offset else "+00:00"
    return f"{parsed.strftime('%d %b %Y %H:%M:%S')} UTC{offset}"


def _build_version_text(*, label: str, commit: str, commit_date_friendly: str) -> str:
    if str(label).strip():
        return f"{label} {commit} ({commit_date_friendly})"
    return f"{commit} ({commit_date_friendly})"


def _build_version_payload(
    *,
    component: str,
    commit: str,
    commit_date: str,
    label: str,
    package_version: str,
) -> dict[str, str]:
    """Build Git provenance metadata with the component's release version.

    Args:
        component: Component identifier written to the payload.
        commit: Git revision identifying the source checkout.
        commit_date: Commit timestamp in ISO format.
        label: Latest reachable Git tag retained as provenance.
        package_version: Release version declared by the component package.
    """
    effective_label = _resolve_effective_label(
        label,
        package_version=package_version,
    )
    commit_date_friendly = _friendly_datetime_text(commit_date)
    version_text = _build_version_text(
        label=effective_label,
        commit=commit,
        commit_date_friendly=commit_date_friendly,
    )
    return {
        KEY_COMPONENT: component,
        KEY_GIT_LABEL: label,
        KEY_EFFECTIVE_LABEL: effective_label,
        KEY_GIT_COMMIT: commit,
        KEY_GIT_COMMIT_DATE: commit_date,
        KEY_GIT_COMMIT_DATE_FRIENDLY: commit_date_friendly,
        KEY_VERSION: version_text,
        KEY_GENERATED_AT_UTC: datetime.now(UTC).replace(microsecond=0).isoformat(),
    }


def _write_json(path: Path, payload: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser for refreshing component version metadata."""
    parser = argparse.ArgumentParser(
        description="Generate component release and Git provenance metadata."
    )
    parser.add_argument(
        "--repo-root",
        type=str,
        default=str(Path(__file__).resolve().parents[3]),
        help="repository root path",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="suppress per-file update output",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Generate and write version metadata files for all configured components."""
    args = _build_parser().parse_args(argv)
    repo_root = Path(args.repo_root).expanduser().resolve()
    commit = _resolve_git_commit(repo_root)
    commit_date = _resolve_git_commit_date(repo_root)
    label = _resolve_latest_git_label(repo_root)

    for component, relative_target in COMPONENT_VERSION_TARGETS.items():
        target_path = repo_root / relative_target
        payload = _build_version_payload(
            component=component,
            commit=commit,
            commit_date=commit_date,
            label=label,
            package_version=_read_package_version(repo_root, component),
        )
        _write_json(target_path, payload)
        if not args.quiet:
            print(f"[version] updated {component}: {target_path}")
        for secondary_target in SECONDARY_COMPONENT_VERSION_TARGETS.get(component, ()):
            secondary_path = repo_root / secondary_target
            _write_json(secondary_path, payload)
            if not args.quiet:
                print(f"[version] updated {component}: {secondary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
