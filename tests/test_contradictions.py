"""Contradiction detection between decision notes (#282)."""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

from agent_memory.resolve import find_contradictions

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def _decision(note_id, text, **extra):
    record = {
        "id": note_id,
        "text": text,
        "session": "default",
        "tags": [],
        "timestamp": "2026-12-01T00:00:00+00:00",
        "recorded_at": "2026-12-01T00:00:00+00:00",
        "policy_key": "login.rate_limit",
        "scope": "all",
        "effective_from": "2026-12-01",
    }
    record.update(extra)
    return record


def _run(tmp_path, *args):
    return subprocess.run(
        [sys.executable, "-m", "agent_memory", "--store", str(tmp_path / "memory.jsonl"), *args],
        capture_output=True,
        text=True,
        cwd=".",
        env=dict(os.environ),
        check=False,
    )


def _write_store(tmp_path, records):
    path = tmp_path / "memory.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def test_overlap_reports_both_ids():
    found = find_contradictions(
        [_decision("aaaa0001", "5"), _decision("aaaa0002", "3", scope="mobile")], now=NOW
    )
    assert len(found) == 1
    assert found[0]["source_ids"] == ["aaaa0001", "aaaa0002"]
    assert found[0]["policy_key"] == "login.rate_limit"
    assert found[0]["scope"] == "mobile"


def test_superseded_note_does_not_warn():
    records = [
        _decision("aaaa0001", "5"),
        _decision("aaaa0002", "3", supersedes="aaaa0001"),
    ]
    assert find_contradictions(records, now=NOW) == []


def test_expired_note_does_not_warn():
    records = [
        _decision("aaaa0001", "5", valid_until="2026-12-10"),
        _decision("aaaa0002", "3"),
    ]
    assert find_contradictions(records, now=NOW) == []
    # The same pair was a live contradiction before the expiry.
    before = datetime(2026, 12, 5, tzinfo=timezone.utc)
    assert len(find_contradictions(records, now=before)) == 1


def test_scope_cases():
    disjoint = [
        _decision("aaaa0001", "5", scope="mobile"),
        _decision("aaaa0002", "3", scope="web"),
    ]
    assert find_contradictions(disjoint, now=NOW) == []
    overlapping = [
        _decision("aaaa0001", "5", scope="all"),
        _decision("aaaa0002", "3", scope="web"),
    ]
    assert len(find_contradictions(overlapping, now=NOW)) == 1
    assert find_contradictions(overlapping, scope="mobile", now=NOW) == []
    assert len(find_contradictions(overlapping, scope="web", now=NOW)) == 1


def test_non_decision_and_same_text_notes_are_ignored():
    plain = {"id": "bbbb0001", "text": "5", "timestamp": "2026-12-01T00:00:00+00:00"}
    plain_two = {"id": "bbbb0002", "text": "3", "timestamp": "2026-12-01T00:00:00+00:00"}
    assert find_contradictions([plain, plain_two], now=NOW) == []
    same = [_decision("aaaa0001", "5"), _decision("aaaa0002", "5")]
    assert find_contradictions(same, now=NOW) == []


def test_non_overlapping_validity_does_not_warn():
    records = [
        _decision("aaaa0001", "5", valid_until="2027-01-01"),
        _decision("aaaa0002", "3", effective_from="2027-01-01"),
    ]
    assert find_contradictions(records, now=NOW) == []


def test_cli_doctor_warns_with_both_ids_and_exits_zero(tmp_path):
    _write_store(
        tmp_path,
        [_decision("aaaa0001", "5"), _decision("aaaa0002", "3", scope="mobile")],
    )
    result = _run(tmp_path, "doctor")
    assert result.returncode == 0, result.stderr
    assert "1 warning" in result.stdout
    assert "contradiction: notes aaaa0001 and aaaa0002" in result.stdout
    assert "login.rate_limit" in result.stdout


def test_cli_doctor_expired_and_superseded_do_not_warn(tmp_path):
    _write_store(
        tmp_path,
        [
            _decision("aaaa0001", "5", effective_from="2019-01-01", valid_until="2020-01-01"),
            _decision("aaaa0002", "3"),
            _decision("aaaa0003", "9", policy_key="other.key"),
            _decision("aaaa0004", "7", policy_key="other.key", supersedes="aaaa0003"),
        ],
    )
    result = _run(tmp_path, "doctor")
    assert result.returncode == 0, result.stderr
    assert "contradiction" not in result.stdout
    assert "warning" not in result.stdout


def test_cli_conflicts_without_key_checks_whole_store(tmp_path):
    _write_store(
        tmp_path,
        [
            _decision("aaaa0001", "5"),
            _decision("aaaa0002", "3", scope="mobile"),
            _decision("aaaa0003", "on", policy_key="feature.flag"),
            _decision("aaaa0004", "off", policy_key="feature.flag"),
        ],
    )
    result = _run(tmp_path, "conflicts")
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["policy_key"] is None
    assert out["count"] == 2
    assert [c["source_ids"] for c in out["conflicts"]] == [
        ["aaaa0003", "aaaa0004"],
        ["aaaa0001", "aaaa0002"],
    ]
    # One key keeps the existing shape.
    one = _run(tmp_path, "conflicts", "login.rate_limit")
    assert json.loads(one.stdout)["count"] == 1
