"""Duplicate and near-duplicate detection in doctor (#281)."""

import json
import os
import subprocess
import sys

from agent_memory.search import NEAR_DUPLICATE_THRESHOLD, duplicate_pairs

LONG = (
    "the login session token refresh flow retries twice before "
    "showing the error banner to the user on mobile devices and then "
    "logs the failure with the session id and the device model for "
    "support follow up review"
)


def _note(note_id, text):
    return {
        "id": note_id,
        "text": text,
        "session": "default",
        "tags": [],
        "timestamp": "2026-12-01T00:00:00+00:00",
    }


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
    (tmp_path / "memory.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8"
    )


def test_exact_duplicates_ignore_case_and_punctuation():
    pairs = duplicate_pairs(
        [_note("aaaa0001", "Fixed login bug!"), _note("aaaa0002", "fixed login bug")]
    )
    assert len(pairs) == 1
    assert pairs[0]["kind"] == "exact"
    assert pairs[0]["source_ids"] == ["aaaa0001", "aaaa0002"]
    assert pairs[0]["similarity"] == 1.0


def test_near_duplicate_above_threshold_is_reported():
    changed = LONG.replace("mobile", "tablet")
    pairs = duplicate_pairs([_note("aaaa0001", LONG), _note("aaaa0002", changed)])
    assert len(pairs) == 1
    assert pairs[0]["kind"] == "near"
    assert pairs[0]["source_ids"] == ["aaaa0001", "aaaa0002"]
    assert pairs[0]["similarity"] >= NEAR_DUPLICATE_THRESHOLD


def test_related_but_different_notes_are_not_reported():
    pairs = duplicate_pairs(
        [
            _note("aaaa0001", "login session token expired for mobile users"),
            _note("aaaa0002", "database migration plan for the billing tables"),
            _note("aaaa0003", "login page copy review with the design team"),
        ]
    )
    assert pairs == []


def test_empty_notes_are_ignored():
    assert duplicate_pairs([_note("aaaa0001", ""), _note("aaaa0002", "   ")]) == []


def test_large_store_guard_caps_near_check_but_not_exact():
    changed = LONG.replace("mobile", "tablet")
    records = [_note("aaaa0001", LONG), _note("aaaa0002", changed)]
    records += [_note(f"bbbb{i:04d}", f"unrelated filler topic number {i}") for i in range(5)]
    records.append(_note("aaaa0003", LONG))
    # With a cap of 3, the near pair at the start is outside the recent
    # window, but the exact duplicate across the whole store still pairs.
    pairs = duplicate_pairs(records, max_near_notes=3)
    kinds = {(tuple(p["source_ids"]), p["kind"]) for p in pairs}
    assert (("aaaa0001", "aaaa0003"), "exact") in kinds
    assert (("aaaa0001", "aaaa0002"), "near") not in kinds


def test_cli_doctor_warns_exact_and_near_and_exits_zero(tmp_path):
    _write_store(
        tmp_path,
        [
            _note("aaaa0001", "fixed login bug"),
            _note("aaaa0002", "Fixed login bug!"),
            _note("aaaa0003", LONG),
            _note("aaaa0004", LONG.replace("mobile", "tablet")),
        ],
    )
    result = _run(tmp_path, "doctor")
    assert result.returncode == 0, result.stderr
    assert "exact duplicate: notes aaaa0001 and aaaa0002" in result.stdout
    assert "near-duplicate: notes aaaa0003 and aaaa0004" in result.stdout
    assert "threshold 0.9" in result.stdout
    assert "2 warnings" in result.stdout


def test_cli_doctor_clean_store_has_no_duplicate_warning(tmp_path):
    _write_store(
        tmp_path,
        [
            _note("aaaa0001", "login session token expired"),
            _note("aaaa0002", "database migration plan"),
        ],
    )
    result = _run(tmp_path, "doctor")
    assert result.returncode == 0, result.stderr
    assert "duplicate" not in result.stdout
    assert "warning" not in result.stdout
