"""Tests for `export --format html` (#323)."""

import json
import os
import subprocess
import sys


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


def test_export_html_standalone_document_with_metadata(tmp_path):
    _write_store(
        tmp_path,
        [
            {
                "id": "a1b2",
                "timestamp": "2026-12-20T09:00:00+00:00",
                "session": "auth",
                "title": "Login fix",
                "text": "Raised the limit.\nSecond line.",
                "tags": ["bug", "auth"],
            },
            {
                "id": "c3d4",
                "timestamp": "2026-12-21T09:00:00+00:00",
                "session": "web",
                "text": "Untitled note",
                "tags": [],
            },
        ],
    )
    result = _run(tmp_path, "export", "--format", "html")
    assert result.returncode == 0, result.stderr
    page = result.stdout
    assert page.startswith("<!DOCTYPE html>")
    assert '<meta charset="utf-8">' in page
    assert page.rstrip().endswith("</html>")
    assert "<h2>Login fix</h2>" in page
    assert "<h2>Note c3d4</h2>" in page
    assert "2026-12-20T09:00:00+00:00" in page
    assert "Session: auth" in page
    assert "<li>bug</li>" in page
    assert "Raised the limit.\nSecond line." in page


def test_export_html_escapes_user_content(tmp_path):
    _write_store(
        tmp_path,
        [
            {
                "id": "x<script>",
                "timestamp": "2026-12-20T09:00:00+00:00",
                "session": 'a"b',
                "title": "<script>alert(1)</script>",
                "text": "Tom & Jerry <b>bold</b>",
                "tags": ["<img src=x>"],
            }
        ],
    )
    result = _run(tmp_path, "export", "--format", "html")
    assert result.returncode == 0, result.stderr
    assert "<script>alert(1)</script>" not in result.stdout
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in result.stdout
    assert "Tom &amp; Jerry &lt;b&gt;bold&lt;/b&gt;" in result.stdout
    assert "<img src=x>" not in result.stdout
    assert "&lt;img src=x&gt;" in result.stdout


def test_export_html_empty_store_is_valid_page(tmp_path):
    result = _run(tmp_path, "export", "--format", "html")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("<!DOCTYPE html>")
    assert "No notes to export." in result.stdout
    assert result.stdout.rstrip().endswith("</html>")


def test_export_html_out_file_and_tag_filter(tmp_path):
    _write_store(
        tmp_path,
        [
            {
                "id": "a1",
                "timestamp": "2026-12-20T09:00:00+00:00",
                "session": "s",
                "text": "keep me",
                "tags": ["bug"],
            },
            {
                "id": "b2",
                "timestamp": "2026-12-20T10:00:00+00:00",
                "session": "s",
                "text": "drop me",
                "tags": ["ui"],
            },
        ],
    )
    out = tmp_path / "notes.html"
    result = _run(tmp_path, "export", "--format", "html", "--tag", "bug", "--out", str(out))
    assert result.returncode == 0, result.stderr
    page = out.read_text(encoding="utf-8")
    assert "keep me" in page
    assert "drop me" not in page


def test_export_default_format_unchanged(tmp_path):
    _write_store(
        tmp_path,
        [
            {
                "id": "a1",
                "timestamp": "2026-12-20T09:00:00+00:00",
                "session": "s",
                "text": "plain csv note",
                "tags": ["bug"],
            }
        ],
    )
    result = _run(tmp_path, "export")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "id,timestamp,session,text,tags"
    assert "plain csv note" in result.stdout


def test_export_html_rejects_columns(tmp_path):
    result = _run(tmp_path, "export", "--format", "html", "--columns", "text")
    assert result.returncode == 2
    assert "--columns only works with --format csv" in result.stderr
