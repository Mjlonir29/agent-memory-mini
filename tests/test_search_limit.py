"""Tests for `search --limit`: cap the number of results (#328)."""

import json
import os
import subprocess
import sys

import pytest


def _run(tmp_path, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_MEMORY_")}
    return subprocess.run(
        [sys.executable, "-m", "agent_memory", "--store", str(tmp_path / "memory.jsonl"), *args],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=env,
        check=False,
    )


def _seed(tmp_path, count=5):
    notes = [
        {
            "id": f"note{index:04d}",
            "timestamp": f"2026-01-{index + 1:02d}T09:00:00+00:00",
            "session": "work",
            "text": f"login note number {index}",
            "tags": [],
        }
        for index in range(count)
    ]
    store_file = tmp_path / "memory.jsonl"
    store_file.write_text("".join(json.dumps(n) + "\n" for n in notes), encoding="utf-8")


def _ids(result):
    assert result.returncode == 0, result.stderr
    return [row["id"] for row in json.loads(result.stdout)]


def test_search_limit_caps_results_keeping_existing_order(tmp_path):
    _seed(tmp_path)
    unlimited = _ids(_run(tmp_path, "search", "login", "--limit", "100"))
    assert len(unlimited) == 5
    limited = _ids(_run(tmp_path, "search", "login", "--limit", "2"))
    assert limited == unlimited[:2]
    assert _ids(_run(tmp_path, "search", "login", "--limit", "1")) == unlimited[:1]


def test_search_limit_larger_than_matches_returns_all_matches(tmp_path):
    _seed(tmp_path, count=3)
    assert len(_ids(_run(tmp_path, "search", "login", "--limit", "999"))) == 3


def test_search_without_limit_keeps_default_behaviour(tmp_path):
    _seed(tmp_path, count=12)
    # The documented default cap is 10, exactly as before this flag was
    # covered here; the first 10 of the full ranking come back.
    default = _ids(_run(tmp_path, "search", "login"))
    assert len(default) == 10
    assert default == _ids(_run(tmp_path, "search", "login", "--limit", "100"))[:10]


@pytest.mark.parametrize("limit", ["0", "-1", "-100"])
def test_search_limit_rejects_zero_and_negative(tmp_path, limit):
    _seed(tmp_path)
    result = _run(tmp_path, "search", "login", "--limit", limit)
    assert result.returncode == 2
    assert "--limit must be a positive integer" in result.stderr


@pytest.mark.parametrize("limit", ["abc", "1.5", "two"])
def test_search_limit_rejects_non_numeric(tmp_path, limit):
    _seed(tmp_path)
    result = _run(tmp_path, "search", "login", "--limit", limit)
    assert result.returncode == 2
    assert "invalid int value" in result.stderr


def test_search_help_mentions_limit_flag(tmp_path):
    result = _run(tmp_path, "search", "--help")
    assert result.returncode == 0, result.stderr
    assert "--limit" in result.stdout
    assert "Maximum notes to return" in result.stdout
