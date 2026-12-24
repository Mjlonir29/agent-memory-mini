"""Local web dashboard: `agent-memory ui`.

Stdlib only, local only. The server refuses non-local bind hosts,
every request (page included) needs the bearer token printed in the
startup URL, mutations additionally need a custom header (CSRF
guard), the Host header must name this machine (DNS rebinding
guard), and the page renders note text with textContent only, so a
stored note cannot inject markup into the dashboard.
"""

from __future__ import annotations

import json
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import graph as graph_mod
from .api import Memory

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_LIMIT = 500
MAX_BODY = 1_000_000

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>agent-memory ui</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#0f1115;color:#e8eaf0}
header{padding:14px 20px;border-bottom:1px solid
#262b36;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:18px;margin:0} .muted{color:#9aa3b2;font-size:13px}
main{display:grid;grid-template-columns:minmax(280px,1fr)
minmax(300px,1.2fr);gap:0;min-height:calc(100vh - 57px)}
section{padding:16px 20px} section+section{border-left:1px solid #262b36}
input,textarea,button{font:inherit;border-radius:8px;border:1px solid
#333a48;background:#171b23;color:#e8eaf0;padding:8px 10px}
button{cursor:pointer} button:hover{background:#1f2531} .danger{border-color:#7a2e35}
#q{flex:1;min-width:200px} .note{padding:10px;border:1px solid #262b36;border-radius:10px;margin:8px
0;cursor:pointer}
.note:hover,.note.sel{border-color:#4c7dd9} .tags{color:#8fb3f5;font-size:12px}
textarea{width:100%;min-height:120px;box-sizing:border-box}
#tags{width:100%;box-sizing:border-box;margin:8px 0}
.row{display:flex;gap:8px;margin:8px 0;flex-wrap:wrap}
canvas{width:100%;height:340px;background:#12151c;border:1px solid #262b36;border-radius:10px}
@media(max-width:800px){main{grid-template-columns:1fr}section+section{border-left:0}}
</style></head><body>
<header><h1>agent-memory</h1><input id="q" placeholder="Search memories">
<button id="search">Search</button><button id="all">All</button>
<span class="muted" id="count"></span></header>
<main>
<section><h2>Memories</h2><div id="list"></div></section>
<section><h2>Detail</h2><div class="muted" id="meta">Select a memory, or write a new one.</div>
<textarea id="text" placeholder="Memory text"></textarea>
<input id="tags" placeholder="tags, comma separated">
<div class="row"><button id="save">Save edit</button><button id="add">Add new</button>
<button id="del" class="danger">Delete</button></div>
<h2>Graph</h2><canvas id="graph" width="640" height="340"></canvas>
<div class="muted">Links and shared tags. Click a node to open it.</div></section>
</main>
<script>
const token=new URLSearchParams(location.search).get("token")||"";
let notes=[],selected=null,nodes=[];
async function api(path,opts){opts=opts||{};opts.headers=Object.assign(
 {"Authorization":"Bearer "+token,"X-Agent-Memory-UI":"1",
  "Content-Type":"application/json"},opts.headers||{});
 const r=await fetch(path,opts);const d=await r.json().catch(()=>({}));
 if(!r.ok)throw new Error(d.error||r.status);return d;}
function el(tag,text,cls){const e=document.createElement(tag);
 if(text)e.textContent=text;if(cls)e.className=cls;return e;}
function render(){const list=document.getElementById("list");list.replaceChildren();
 document.getElementById("count").textContent=notes.length+" shown";
 for(const n of notes){const d=el("div",null,"note"+(selected===n.id?" sel":""));
  d.append(el("div",n.text),el("div",(n.tags||[]).join(", ")+"  "+(n.ts||n.created_at||""),"tags"));
  d.onclick=()=>select(n);list.append(d);}}
function select(n){selected=n.id;document.getElementById("text").value=n.text||"";
 document.getElementById("tags").value=(n.tags||[]).join(", ");
 document.getElementById("meta").textContent=n.id+"  session: "+(n.session||"default");
 render();}
async function load(q){notes=await api("/api/notes?limit=200"+(q?"&q="+encodeURIComponent(q):""));
 render();drawGraph();}
async function drawGraph(){const g=await api("/api/graph?limit=200");nodes=g.nodes;
 const c=document.getElementById("graph"),x=c.getContext("2d");
 x.clearRect(0,0,c.width,c.height);const pos={};
 nodes.forEach((n,i)=>{const a=2*Math.PI*i/Math.max(nodes.length,1);
  pos[n.id]=[c.width/2+Math.cos(a)*c.width*0.38,c.height/2+Math.sin(a)*c.height*0.38];});
 x.strokeStyle="#3a4356";for(const e of g.edges){const a=pos[e.source],b=pos[e.target];
  if(!a||!b)continue;x.lineWidth=1+e.weight*2;x.beginPath();
  x.moveTo(a[0],a[1]);x.lineTo(b[0],b[1]);x.stroke();}
 for(const n of nodes){const p=pos[n.id];n._x=p[0];n._y=p[1];
  x.fillStyle=n.id===selected?"#e8b34b":"#4c7dd9";x.beginPath();
  x.arc(p[0],p[1],7,0,7);x.fill();x.fillStyle="#c9d2e0";x.font="11px system-ui";
  x.fillText(n.label.slice(0,28),p[0]+10,p[1]+4);}}
document.getElementById("graph").onclick=e=>{const c=e.target,r=c.getBoundingClientRect();
 const mx=(e.clientX-r.left)*c.width/r.width,my=(e.clientY-r.top)*c.height/r.height;
 const n=nodes.find(n=>Math.hypot(n._x-mx,n._y-my)<12);
 if(n){const note=notes.find(v=>v.id===n.id);if(note)select(note);}};
function tags(){return document.getElementById("tags").value.split(",")
 .map(s=>s.trim()).filter(Boolean);}
async function act(fn){try{await fn();await load(document.getElementById("q").value);}
 catch(e){alert(e.message);}}
document.getElementById("search").onclick=()=>act(()=>load(document.getElementById("q").value));
document.getElementById("all").onclick=()=>act(()=>{document.getElementById("q").value="";return
load("");});
document.getElementById("q").onkeydown=e=>{if(e.key==="Enter")document.getElementById("search").click();};
document.getElementById("save").onclick=()=>act(async()=>{if(!selected)throw new Error("select a
memory first");
 await api("/api/notes/"+selected,{method:"POST",body:JSON.stringify(
  {text:document.getElementById("text").value,tags:tags()})});});
document.getElementById("add").onclick=()=>act(async()=>{
 await api("/api/notes",{method:"POST",body:JSON.stringify(
  {text:document.getElementById("text").value,tags:tags()})});selected=null;});
document.getElementById("del").onclick=()=>act(async()=>{if(!selected)throw new Error("select a
memory first");
 if(!confirm("Delete this memory?"))return;
 await api("/api/notes/"+selected,{method:"DELETE"});selected=null;
 document.getElementById("text").value="";});
load("").catch(e=>alert(e.message));
</script></body></html>
"""


def _limit(params: dict, default: int) -> int:
    raw = params.get("limit", [None])[0]
    if raw is None:
        return default
    value = int(raw)
    if value < 1:
        raise ValueError("limit")
    return min(value, MAX_LIMIT)


def graph_payload(memory: Memory, limit: int = 200) -> dict:
    """Nodes and edges for the dashboard graph, newest notes first."""
    records = memory.list(limit=limit)
    keep = {str(r.get("id", "")).lower() for r in records}
    adjacency = graph_mod.build_graph(records)
    nodes = [
        {
            "id": str(r.get("id", "")),
            "label": str(r.get("text", ""))[:60],
            "tags": r.get("tags", []),
            "session": r.get("session", "default"),
        }
        for r in records
        if r.get("id")
    ]
    edges = []
    seen: set = set()
    for src, neighbours in adjacency.items():
        for dst, edge in neighbours.items():
            key = tuple(sorted((src, dst)))
            if key in seen or src not in keep or dst not in keep:
                continue
            seen.add(key)
            edges.append(
                {
                    "source": src,
                    "target": dst,
                    "weight": round(edge["weight"], 4),
                    "via": edge["via"],
                }
            )
    return {"nodes": nodes, "edges": edges}


def make_handler(memory: Memory, token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; connect-src 'self'; img-src data:",
            )
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload) -> None:
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            name = host[1:].split("]")[0] if host.startswith("[") else host.split(":")[0]
            return name in LOCAL_HOSTS

        def _authed(self, params: dict) -> bool:
            header = self.headers.get("Authorization", "")
            given = header[7:] if header.startswith("Bearer ") else params.get("token", [""])[0]
            return bool(given) and secrets.compare_digest(given, token)

        def _guard(self, params: dict, mutation: bool = False) -> bool:
            if not self._host_ok():
                self._json(403, {"error": "local access only"})
                return False
            if not self._authed(params):
                self._json(401, {"error": "unauthorized"})
                return False
            if mutation and self.headers.get("X-Agent-Memory-UI") != "1":
                self._json(403, {"error": "missing dashboard header"})
                return False
            return True

        def _body(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                self._json(400, {"error": "invalid body size"})
                return None
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                self._json(400, {"error": "invalid JSON body"})
                return None
            if not isinstance(data, dict):
                self._json(400, {"error": "JSON object required"})
                return None
            return data

        @staticmethod
        def _tags(data: dict) -> list | None:
            tags = data.get("tags")
            if tags is None:
                return None
            if isinstance(tags, list) and all(isinstance(t, str) for t in tags):
                return tags
            return []

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)
            if not self._guard(params):
                return
            try:
                if parsed.path in ("/", "/index.html"):
                    return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
                if parsed.path == "/api/notes":
                    q = params.get("q", [""])[0].strip()
                    limit = _limit(params, 100)
                    notes = memory.search(q, limit=limit) if q else memory.list(limit=limit)
                    return self._json(200, list(reversed(notes)) if not q else notes)
                if parsed.path == "/api/graph":
                    return self._json(200, graph_payload(memory, _limit(params, 200)))
                if parsed.path == "/api/count":
                    return self._json(200, {"count": memory.count()})
            except ValueError:
                return self._json(400, {"error": "limit must be a positive integer"})
            return self._json(404, {"error": "not found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if not self._guard(parse_qs(parsed.query), mutation=True):
                return
            data = self._body()
            if data is None:
                return
            tags = self._tags(data)
            if tags == [] and data.get("tags") not in (None, []):
                return self._json(400, {"error": "tags must be a list of strings"})
            text = data.get("text")
            try:
                if parsed.path == "/api/notes":
                    if not str(text or "").strip():
                        return self._json(400, {"error": "text is required"})
                    return self._json(201, memory.remember(str(text), tags=tags))
                if parsed.path.startswith("/api/notes/"):
                    note_id = unquote(parsed.path[len("/api/notes/") :])
                    if text is not None and not str(text).strip():
                        return self._json(400, {"error": "text must not be empty"})
                    record = memory.update(
                        note_id, text=None if text is None else str(text), tags=tags
                    )
                    if record is None:
                        return self._json(404, {"error": "note not found"})
                    return self._json(200, record)
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            return self._json(404, {"error": "not found"})

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            if not self._guard(parse_qs(parsed.query), mutation=True):
                return
            if parsed.path.startswith("/api/notes/"):
                note_id = unquote(parsed.path[len("/api/notes/") :])
                if memory.delete(note_id):
                    return self._json(200, {"deleted": note_id})
                return self._json(404, {"error": "note not found"})
            return self._json(404, {"error": "not found"})

    return Handler


def make_server(memory: Memory, host: str, port: int, token: str) -> ThreadingHTTPServer:
    if host not in LOCAL_HOSTS:
        raise ValueError("ui binds local hosts only (127.0.0.1, localhost, ::1)")
    return ThreadingHTTPServer((host, port), make_handler(memory, token))


def serve(
    store=None,
    *,
    host: str = "127.0.0.1",
    port: int = 8766,
    token: str | None = None,
    open_browser: bool = True,
) -> int:
    if host not in LOCAL_HOSTS:
        print("error: ui binds local hosts only (127.0.0.1, localhost, ::1)", file=sys.stderr)
        return 2
    token = token or secrets.token_urlsafe(24)
    memory = Memory(store)
    httpd = make_server(memory, host, port, token)
    shown = f"[{host}]" if ":" in host else host
    url = f"http://{shown}:{httpd.server_address[1]}/?token={token}"
    print(f"agent-memory ui on {url} (Ctrl-C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("stopped", flush=True)
    finally:
        httpd.server_close()
    return 0
