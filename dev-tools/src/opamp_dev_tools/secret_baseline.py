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

"""Compare detect-secrets findings with a reviewed repository baseline."""

from __future__ import annotations

import json
from collections import Counter

DETECT_SECRETS_RESULTS_KEY = "results"  # pragma: allowlist secret
DETECT_SECRETS_HASH_KEY = "hashed_secret"  # pragma: allowlist secret
DETECT_SECRETS_TYPE_KEY = "type"
LINE_NUMBER_KEY = "line_number"


def unreviewed_detect_secret_findings(
    scan_output: str,
    baseline_output: str,
) -> list[tuple[str, int]]:
    """Return findings whose path, type, and hash exceed the reviewed baseline.

    Parameters
    ----------
    scan_output:
        Current detect-secrets JSON output.
    baseline_output:
        Reviewed baseline JSON, or an empty results object when no baseline exists.
    """
    current_results = json.loads(scan_output.strip() or "{}").get(DETECT_SECRETS_RESULTS_KEY, {})
    baseline_results = json.loads(baseline_output.strip() or "{}").get(
        DETECT_SECRETS_RESULTS_KEY, {}
    )
    if not isinstance(current_results, dict) or not isinstance(baseline_results, dict):
        raise ValueError("detect-secrets results must be JSON objects")

    reviewed_counts = Counter(
        (
            path.replace("\\", "/"),
            match.get(DETECT_SECRETS_TYPE_KEY),
            match.get(DETECT_SECRETS_HASH_KEY),
        )
        for path, matches in baseline_results.items()
        if isinstance(matches, list)
        for match in matches
        if isinstance(match, dict)
    )
    unreviewed_findings: list[tuple[str, int]] = []
    for path, matches in current_results.items():
        if not isinstance(matches, list):
            continue
        for match in matches:
            if not isinstance(match, dict):
                continue
            fingerprint = (
                path.replace("\\", "/"),
                match.get(DETECT_SECRETS_TYPE_KEY),
                match.get(DETECT_SECRETS_HASH_KEY),
            )
            if fingerprint[2] and reviewed_counts[fingerprint] > 0:
                reviewed_counts[fingerprint] -= 1
                continue
            unreviewed_findings.append((str(path), int(match.get(LINE_NUMBER_KEY, 0) or 0)))
    return unreviewed_findings
