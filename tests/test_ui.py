"""agent-memory ui dashboard: local only, token auth, CRUD, graph."""

import http.client
import json
import threading

import pytest

from agent_memory import ui as ui_mod
from agent_memory.api import Memory

TOKEN = "test-token"


@pytest.fixture()
def server(tmp_path):
    memory = Memory(tmp_path / "memory.jsonl")
    first = memory.remember("deploy uses blue green", tags=["ops"])
    memory.remember("deploy checklist lives in docs", tags=["ops"], links=[first["id"]])
    memory.remember("unrelated lunch note", tags=["food"])
    httpd = ui_mod.make_server(memory, "127.0.0.1", 0, TOKEN)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1], memory
    httpd.shutdown()
    httpd.server_close()


def call(port, method, path, body=None, token=TOKEN, headers=None, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    sent = {}
    if token:
        sent["Authorization"] = f"Bearer {token}"
    sent.update(headers or {})
    if host:
        sent["Host"] = host
    payload = json.dumps(body) if body is not None else None
    conn.request(method, path, body=payload, headers=sent)
    response = conn.getresponse()
    raw = response.read()
    conn.close()
    try:
        data = json.loads(raw)
    except ValueError:
        data = raw.decode("utf-8", "replace")
    return response.status, data, dict(response.getheaders())


def test_page_requires_token_and_sets_security_headers(server):
    port, _ = server
    status, _, _ = call(port, "GET", "/", token=None)
    assert status == 401
    status, page, headers = call(port, "GET", f"/?token={TOKEN}", token=None)
    assert status == 200
    assert "agent-memory" in page and "Graph" in page
    assert "textContent" in page
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'none'" in headers["Content-Security-Policy"]


def test_wrong_token_and_foreign_host_rejected(server):
    port, _ = server
    assert call(port, "GET", "/api/notes", token="nope")[0] == 401
    assert call(port, "GET", "/api/notes", host="evil.example")[0] == 403
    assert call(port, "GET", "/api/notes", host="localhost:8766")[0] == 200


def test_list_search_count_and_limit(server):
    port, _ = server
    status, notes, _ = call(port, "GET", "/api/notes")
    assert status == 200 and len(notes) == 3
    assert notes[0]["text"] == "unrelated lunch note"  # newest first
    status, hits, _ = call(port, "GET", "/api/notes?q=deploy")
    assert status == 200 and len(hits) == 2
    assert call(port, "GET", "/api/count")[1] == {"count": 3}
    assert call(port, "GET", "/api/notes?limit=0")[0] == 400
    assert call(port, "GET", "/api/notes?limit=abc")[0] == 400
    assert call(port, "GET", "/api/nope")[0] == 404


def test_graph_payload_has_link_and_tag_edges(server):
    port, _ = server
    status, graph, _ = call(port, "GET", "/api/graph")
    assert status == 200
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 1
    edge = graph["edges"][0]
    # The ops tag sits on 2 of 3 notes, so the shared-tag edge is
    # skipped as uninformative and only the explicit link remains.
    assert edge["via"] == ["link"]
    assert 0 < edge["weight"] <= 1.0


def test_graph_payload_shared_tag_edge(tmp_path):
    memory = Memory(tmp_path / "memory.jsonl")
    memory.remember("one", tags=["ops"])
    memory.remember("two", tags=["ops"])
    memory.remember("three", tags=["food"])
    memory.remember("four", tags=["food"])
    graph = ui_mod.graph_payload(memory)
    vias = sorted(tuple(e["via"]) for e in graph["edges"])
    assert vias == [("tag:food",), ("tag:ops",)]


def test_create_edit_delete_round_trip(server):
    port, memory = server
    guard = {"X-Agent-Memory-UI": "1"}
    # Mutations without the dashboard header are refused (CSRF guard).
    assert call(port, "POST", "/api/notes", {"text": "x"})[0] == 403
    status, record, _ = call(
        port, "POST", "/api/notes", {"text": "new fact", "tags": ["a"]}, headers=guard
    )
    assert status == 201
    note_id = record["id"]
    status, edited, _ = call(
        port,
        "POST",
        f"/api/notes/{note_id}",
        {"text": "edited fact", "tags": ["b"]},
        headers=guard,
    )
    assert status == 200 and edited["text"] == "edited fact" and edited["tags"] == ["b"]
    assert memory.search("edited fact")
    status, _, _ = call(port, "DELETE", f"/api/notes/{note_id}", headers=guard)
    assert status == 200
    assert memory.count() == 3
    assert call(port, "DELETE", f"/api/notes/{note_id}", headers=guard)[0] == 404


def test_mutation_validation(server):
    port, _ = server
    guard = {"X-Agent-Memory-UI": "1"}
    assert call(port, "POST", "/api/notes", {"text": "  "}, headers=guard)[0] == 400
    assert call(port, "POST", "/api/notes", {"text": "x", "tags": "a"}, headers=guard)[0] == 400
    assert call(port, "POST", "/api/notes/missing", {"text": "x"}, headers=guard)[0] == 404
    assert call(port, "POST", "/api/notes/missing", {"text": " "}, headers=guard)[0] == 400
    assert call(port, "POST", "/api/other", {"text": "x"}, headers=guard)[0] == 404
    assert call(port, "DELETE", "/api/other", headers=guard)[0] == 404
    # Invalid JSON body.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(
        "POST",
        "/api/notes",
        body=b"not json",
        headers={"Authorization": f"Bearer {TOKEN}", **guard},
    )
    assert conn.getresponse().status == 400
    conn.close()


def test_edit_redacts_secrets(server):
    port, memory = server
    guard = {"X-Agent-Memory-UI": "1"}
    _, notes, _ = call(port, "GET", "/api/notes?q=lunch")
    note_id = notes[0]["id"]
    status, edited, _ = call(
        port,
        "POST",
        f"/api/notes/{note_id}",
        {"text": "key is api_key = sk-live-1234567890abcdef"},
        headers=guard,
    )
    assert status == 200
    assert "sk-live" not in edited["text"]


def test_non_local_host_refused(tmp_path):
    memory = Memory(tmp_path / "memory.jsonl")
    with pytest.raises(ValueError):
        ui_mod.make_server(memory, "0.0.0.0", 0, TOKEN)
    assert ui_mod.serve(tmp_path / "memory.jsonl", host="0.0.0.0", open_browser=False) == 2


def test_body_guards(server):
    port, _ = server
    guard = {"Authorization": f"Bearer {TOKEN}", "X-Agent-Memory-UI": "1"}
    for body, headers in (
        (b"[1, 2]", guard),
        (b"{}", {**guard, "Content-Length": "2000000"}),
        (b"{}", {**guard, "Content-Length": "abc"}),
    ):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.putrequest("POST", "/api/notes", skip_host=False)
        for name, value in headers.items():
            conn.putheader(name, value)
        if "Content-Length" not in headers:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        assert conn.getresponse().status == 400
        conn.close()


def test_serve_prints_url_and_stops(tmp_path, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(ui_mod.webbrowser, "open", opened.append)

    class FakeServer:
        server_address = ("127.0.0.1", 9999)

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    monkeypatch.setattr(ui_mod, "make_server", lambda *a: FakeServer())
    assert ui_mod.serve(tmp_path / "memory.jsonl", token="tok") == 0
    out = capsys.readouterr().out
    assert "http://127.0.0.1:9999/?token=tok" in out
    assert opened and "token=tok" in opened[0]


def test_api_update_delete(tmp_path):
    memory = Memory(tmp_path / "memory.jsonl")
    record = memory.remember("before", tags=["a"])
    assert memory.update(record["id"], text="after")["text"] == "after"
    assert memory.update("missing", text="x") is None
    with pytest.raises(ValueError):
        memory.update(record["id"], text=" ")
    assert memory.delete(record["id"]) is True
    assert memory.delete(record["id"]) is False
