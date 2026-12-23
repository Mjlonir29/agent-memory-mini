"""Scan notes for accidentally stored secrets.

Agents sometimes remember an API key or password verbatim. This
scanner flags note text that looks like a credential so it can be
forgotten and rotated. Findings carry only the note id and the kind
of secret - never the secret itself - so scan output is safe to
paste into an issue or a log.

Patterns cover the common token shapes (AWS, GitHub, OpenAI-style,
Slack, JWTs, private keys) plus generic ``api_key = ...`` /
``password: ...`` assignments. It is a safety net, not a guarantee:
a secret in an unusual format can still slip through.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("github-token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("openai-style-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ),
    (
        "credential-assignment",
        re.compile(
            r"(?i)\b(?:api[_-]?key|access[_-]?token|secret|password|passwd)\b"
            r"\s*[:=]\s*[\"']?[^\s\"']{8,}"
        ),
    ),
]


@dataclass(frozen=True)
class Finding:
    note_id: str
    kind: str


def scan_text(text: str) -> list[str]:
    """Return the kinds of secret found in `text` (each kind once)."""
    kinds: list[str] = []
    for kind, pattern in _PATTERNS:
        if kind not in kinds and pattern.search(text or ""):
            kinds.append(kind)
    return kinds


def scan_records(records) -> list[Finding]:
    """Scan note records (dicts with id/text); return findings."""
    findings: list[Finding] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        for kind in scan_text(str(record.get("text", ""))):
            findings.append(Finding(note_id=str(record.get("id", "?")), kind=kind))
    return findings
