"""Tests for `list --sort title`: alphabetical browsing (#324)."""

import json
import os
import subprocess
import sys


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


def _seed(tmp_path, notes):
    store_file = tmp_path / "memory.jsonl"
    store_file.write_text("".join(json.dumps(n) + "\n" for n in notes), encoding="utf-8")
    return store_file


def _note(note_id, text, day, **extra):
    return {
        "id": note_id,
        "timestamp": f"2026-01-{day:02d}T09:00:00+00:00",
        "session": "work",
        "text": text,
        "tags": [],
        **extra,
    }


def _ids(result):
    assert result.returncode == 0, result.stderr
    return [row["id"] for row in json.loads(result.stdout)]


def test_list_sort_title_orders_alphabetically_case_insensitive(tmp_path):
    _seed(
        tmp_path,
        [
            _note("banana01", "banana bread recipe", 1),
            _note("apple001", "Apple pie recipe", 2),
            _note("cherry01", "cherry tart recipe", 3),
            _note("apricot1", "apricot jam recipe", 4),
        ],
    )
    assert _ids(_run(tmp_path, "list", "--sort", "title")) == [
        "apple001",
        "apricot1",
        "banana01",
        "cherry01",
    ]


def test_list_sort_title_is_stable_for_equal_titles(tmp_path):
    _seed(
        tmp_path,
        [
            _note("first001", "Same title\nfirst body", 1),
            _note("aaa00001", "Aardvark note", 2),
            _note("second01", "same title\nsecond body", 3),
            _note("third001", "SAME TITLE\nthird body", 4),
        ],
    )
    # Equal titles keep store order, in both directions.
    assert _ids(_run(tmp_path, "list", "--sort", "title")) == [
        "aaa00001",
        "first001",
        "second01",
        "third001",
    ]
    assert _ids(_run(tmp_path, "list", "--sort", "title", "--reverse")) == [
        "first001",
        "second01",
        "third001",
        "aaa00001",
    ]


def test_list_sort_title_uses_explicit_title_then_first_line(tmp_path):
    _seed(
        tmp_path,
        [
            _note("zebra001", "body text only", 1, title="Zebra facts"),
            _note("middle01", "\n\n  Middle heading  \nbody", 2),
            _note("apple001", "body text only", 3, title="apple facts"),
        ],
    )
    assert _ids(_run(tmp_path, "list", "--sort", "title")) == [
        "apple001",
        "middle01",
        "zebra001",
    ]


def test_list_sort_title_pages_with_limit_and_offset(tmp_path):
    _seed(
        tmp_path,
        [
            _note("delta001", "delta", 1),
            _note("alpha001", "alpha", 2),
            _note("charlie1", "charlie", 3),
            _note("bravo001", "bravo", 4),
        ],
    )
    assert _ids(_run(tmp_path, "list", "--sort", "title", "--limit", "2")) == [
        "alpha001",
        "bravo001",
    ]
    assert _ids(_run(tmp_path, "list", "--sort", "title", "--limit", "2", "--offset", "2")) == [
        "charlie1",
        "delta001",
    ]


def test_list_default_and_sort_date_order_unchanged(tmp_path):
    _seed(
        tmp_path,
        [
            _note("banana01", "banana", 1),
            _note("apple001", "apple", 2),
            _note("cherry01", "cherry", 3),
        ],
    )
    # Default stays newest first; --sort date names that same order.
    assert _ids(_run(tmp_path, "list")) == ["cherry01", "apple001", "banana01"]
    assert _ids(_run(tmp_path, "list", "--sort", "date")) == ["cherry01", "apple001", "banana01"]


def test_list_sort_invalid_value_lists_valid_options(tmp_path):
    _seed(tmp_path, [_note("apple001", "apple", 1)])
    result = _run(tmp_path, "list", "--sort", "bogus")
    assert result.returncode == 2
    assert "invalid choice" in result.stderr
    assert "date" in result.stderr
    assert "title" in result.stderr


def test_list_sort_title_empty_store(tmp_path):
    assert _ids(_run(tmp_path, "list", "--sort", "title")) == []
