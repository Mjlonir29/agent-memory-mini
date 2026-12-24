"""Tests for `backup --list`: see the available backups (#326)."""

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


def _seed_backups(tmp_path):
    (tmp_path / "memory.jsonl").write_text('{"id": "a"}\n', encoding="utf-8")
    older = tmp_path / "backup-2026-01-01T090000.jsonl"
    newer = tmp_path / "backup-2026-01-03T090000.jsonl"
    older.write_text('{"id": "old"}\n', encoding="utf-8")
    newer.write_text('{"id": "newer note"}\n', encoding="utf-8")
    os.utime(older, (1_767_258_000, 1_767_258_000))  # 2026-01-01 09:00 UTC
    os.utime(newer, (1_767_430_800, 1_767_430_800))  # 2026-01-03 09:00 UTC
    return older, newer


def test_backup_list_shows_name_date_and_size_newest_first(tmp_path):
    older, newer = _seed_backups(tmp_path)
    result = _run(tmp_path, "backup", "--list")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 2
    assert lines[0].startswith(newer.name)
    assert "2026-01-03 09:00:00 UTC" in lines[0]
    assert f"{newer.stat().st_size} bytes" in lines[0]
    assert lines[1].startswith(older.name)
    assert "2026-01-01 09:00:00 UTC" in lines[1]


def test_backup_list_matches_backups_command(tmp_path):
    _seed_backups(tmp_path)
    listed = _run(tmp_path, "backup", "--list")
    plural = _run(tmp_path, "backups")
    assert listed.returncode == 0, listed.stderr
    assert plural.returncode == 0, plural.stderr
    assert listed.stdout == plural.stdout


def test_backup_list_empty_is_clear_message_not_error(tmp_path):
    (tmp_path / "memory.jsonl").write_text('{"id": "a"}\n', encoding="utf-8")
    result = _run(tmp_path, "backup", "--list")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "No backups found."


def test_backup_list_missing_store_is_empty_listing(tmp_path):
    result = _run(tmp_path, "backup", "--list")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "No backups found."
    assert not (tmp_path / "memory.jsonl").exists()


def test_backup_list_creates_modifies_and_deletes_nothing(tmp_path):
    _seed_backups(tmp_path)
    before = {
        path.name: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in tmp_path.iterdir()
        if path.is_file() and not path.name.startswith(".coverage")
    }
    result = _run(tmp_path, "backup", "--list")
    assert result.returncode == 0, result.stderr
    after = {
        path.name: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in tmp_path.iterdir()
        if path.is_file() and not path.name.startswith(".coverage")
    }
    assert after == before


@pytest.mark.parametrize(
    "flags",
    [
        ("--out", "chosen.jsonl"),
        ("--force",),
        ("--verify",),
        ("--keep", "2"),
    ],
)
def test_backup_list_rejects_backup_creating_flags(tmp_path, flags):
    _seed_backups(tmp_path)
    result = _run(tmp_path, "backup", "--list", *flags)
    assert result.returncode == 2
    assert "--list cannot be combined" in result.stderr
    # Nothing was created by the refused combination either.
    assert not (tmp_path / "chosen.jsonl").exists()
    assert len(list(tmp_path.glob("backup-*.jsonl"))) == 2
