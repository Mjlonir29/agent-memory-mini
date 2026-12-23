import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from agent_memory.api import Memory
from agent_memory.audit import AuditLog
from agent_memory.server import make_handler


def test_audit_log_record(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path)
    log.record("GET", "/count", 200, "read", "127.0.0.1")
    entries = [json.loads(line) for line in path.read_text().splitlines()]
    assert entries[0]["method"] == "GET"
    assert entries[0]["status"] == 200
    assert entries[0]["role"] == "read"


@pytest.fixture()
def served(tmp_path):
    memory = Memory(tmp_path / "memory.jsonl")
    audit_path = tmp_path / "audit.jsonl"
    handler = make_handler(memory, "admin-token", {"reader": "read"}, audit_log=audit_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", audit_path
    httpd.shutdown()
    httpd.server_close()


def call(base, path, token, data=None):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


def test_server_audits_without_secrets(served):
    base, audit_path = served
    assert call(base, "/remember", "admin-token", {"text": "secret note text"}) == 201
    assert call(base, "/remember", "reader", {"text": "nope"}) == 403
    assert call(base, "/count", "wrong") == 401
    raw = audit_path.read_text()
    entries = [json.loads(line) for line in raw.splitlines()]
    assert [(e["method"], e["status"], e["role"]) for e in entries] == [
        ("POST", 201, "admin"),
        ("POST", 403, "read"),
        ("GET", 401, None),
    ]
    assert "secret note text" not in raw
    assert "admin-token" not in raw
    assert "reader" not in raw.replace('"role": "read"', "")
