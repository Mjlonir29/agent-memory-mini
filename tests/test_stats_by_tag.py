"""Tests for `stats --by-tag` (#322)."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone


def _run(tmp_path, *args):
    store = tmp_path / "memory.jsonl"
    return subprocess.run(
        [sys.executable, "-m", "agent_memory", "--store", str(store), *args],
        capture_output=True,
        text=True,
        cwd=".",
        env=dict(os.environ),
        check=False,
    )


def _write_store(tmp_path, records):
    store = tmp_path / "memory.jsonl"
    store.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


def _record(record_id, tags=(), days_ago=0):
    stamp = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {
        "id": record_id,
        "timestamp": stamp.isoformat(),
        "session": "default",
        "text": f"note {record_id}",
        "tags": list(tags),
    }


def test_stats_by_tag_counts_and_ordering(tmp_path):
    _write_store(
        tmp_path,
        [
            _record("a", ["Bug", "auth"]),
            _record("b", ["bug"]),
            _record("c", ["ui", "auth"]),
            _record("d", ["bug", "ui"]),
        ],
    )
    result = _run(tmp_path, "stats", "--by-tag")
    assert result.returncode == 0, result.stderr
    # Count descending, ties by tag name; case variants merge.
    assert result.stdout.splitlines() == ["bug: 3", "auth: 2", "ui: 2"]


def test_stats_by_tag_reports_untagged_notes(tmp_path):
    _write_store(tmp_path, [_record("a", ["bug"]), _record("b"), _record("c", ["  "])])
    result = _run(tmp_path, "stats", "--by-tag")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["bug: 1", "(untagged): 2"]


def test_stats_by_tag_empty_store(tmp_path):
    result = _run(tmp_path, "stats", "--by-tag")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "No tags found.\n"


def test_stats_by_tag_only_untagged(tmp_path):
    _write_store(tmp_path, [_record("a"), _record("b")])
    result = _run(tmp_path, "stats", "--by-tag")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["(untagged): 2"]


def test_stats_by_tag_json_and_days_and_top(tmp_path):
    _write_store(
        tmp_path,
        [
            _record("old", ["old"], days_ago=30),
            _record("a", ["bug", "ui"]),
            _record("b", ["bug"]),
            _record("c"),
        ],
    )
    result = _run(tmp_path, "stats", "--by-tag", "--days", "7", "--json")
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1
    assert json.loads(result.stdout) == {
        "by_tag": {"bug": 2, "ui": 1},
        "untagged": 1,
    }

    topped = _run(tmp_path, "stats", "--by-tag", "--days", "7", "--top", "1")
    assert topped.returncode == 0, topped.stderr
    assert topped.stdout.splitlines() == ["bug: 2", "other: 1", "(untagged): 1"]


def test_stats_default_output_unchanged_by_by_tag_flag(tmp_path):
    _write_store(tmp_path, [_record("a", ["bug"]), _record("b")])
    result = _run(tmp_path, "stats")
    assert result.returncode == 0, result.stderr
    stats = json.loads(result.stdout)
    assert stats["total_notes"] == 2
    assert stats["by_tag"] == {"bug": 1}
    assert "untagged" not in stats
