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

"""Verify that the Mermaid wrapper uses the caller's Node.js installation."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


def test_renderer_uses_node_from_path(tmp_path: Path) -> None:
    """Run the wrapper with a fake Node executable supplied through PATH.

    Parameters
    ----------
    tmp_path:
        Isolated repository layout for the renderer and fake executables.
    """
    bash_path = shutil.which("bash")
    if sys.platform == "win32":
        git_bash_path = Path(os.environ.get("ProgramFiles", "")) / "Git" / "bin" / "bash.exe"
        bash_path = str(git_bash_path) if git_bash_path.is_file() else None
    if bash_path is None:
        pytest.skip("Bash is required to exercise the Mermaid renderer")

    script_directory = tmp_path / "scripts"
    script_directory.mkdir()
    renderer_path = script_directory / "render_mermaid_png.sh"
    repository_root = Path(__file__).resolve().parents[1]
    shutil.copyfile(repository_root / "scripts" / renderer_path.name, renderer_path)

    binary_directory = tmp_path / "bin"
    binary_directory.mkdir()
    node_path = binary_directory / "node"
    node_path.write_text("#!/usr/bin/env bash\necho selected-node\n", encoding="utf-8")
    node_path.chmod(0o755)

    mermaid_directory = tmp_path / "tools" / "mermaid"
    mermaid_binary_directory = mermaid_directory / "node_modules" / ".bin"
    mermaid_binary_directory.mkdir(parents=True)
    mermaid_cli_path = mermaid_binary_directory / "mmdc"
    mermaid_cli_path.write_text("#!/usr/bin/env bash\nnode --version\n", encoding="utf-8")
    mermaid_cli_path.chmod(0o755)
    (mermaid_directory / "puppeteer-config.json").write_text("{}\n", encoding="utf-8")

    environment = os.environ.copy()
    environment["PATH"] = os.pathsep.join((str(binary_directory), environment["PATH"]))
    completed = subprocess.run(
        [bash_path, "scripts/render_mermaid_png.sh", "--version"],
        check=False,
        capture_output=True,
        cwd=tmp_path,
        env=environment,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "selected-node"
