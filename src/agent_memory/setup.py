"""Zero-friction setup: wire agent-memory into installed MCP clients.

`agent-memory init --setup` looks for the coding agents a developer is
likely to have - Claude Code, Cursor, VS Code and Codex - and adds the
agent-memory MCP server to each config it finds, so the first run is
one command instead of four hand-edited JSON files.

Safety rules, in order:

- Detection only: a client is configured when its config file, its
  config directory, or its binary on PATH says it is installed.
  Nothing is created for clients that are not there (unless the user
  names them explicitly with --clients).
- Existing config is preserved: other servers and settings stay,
  the file is backed up next to itself (``<name>.bak``) before any
  change, and the write is atomic.
- A config that does not parse (hand-edited JSONC with comments, a
  broken TOML) is skipped with a clear message, never overwritten.
- ``--dry-run`` prints the whole plan and writes nothing.
- Running setup twice is a no-op the second time.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import tempfile
from pathlib import Path

SERVER_NAME = "agent-memory"

# client key -> (display name, binary names for PATH detection)
CLIENTS = {
    "claude": ("Claude Code", ("claude",)),
    "cursor": ("Cursor", ("cursor",)),
    "vscode": ("VS Code", ("code", "code-insiders")),
    "codex": ("Codex", ("codex",)),
}


def mcp_entry(store: str | None = None) -> dict:
    """The MCP server entry every client gets (command plus args)."""
    args = []
    if store:
        # --store is a global flag, so it goes before the subcommand.
        args += ["--store", store]
    args.append("mcp")
    return {"command": "agent-memory", "args": args}


def _config_targets(client: str, home: Path, project: Path) -> list:
    """(path, json_key) pairs for *client*; json_key None means TOML.

    Project-level configs come first where the client supports them
    (they travel with the repo), then the user-level config.
    """
    if client == "claude":
        return [(project / ".mcp.json", "mcpServers"), (home / ".claude.json", "mcpServers")]
    if client == "cursor":
        return [
            (project / ".cursor" / "mcp.json", "mcpServers"),
            (home / ".cursor" / "mcp.json", "mcpServers"),
        ]
    if client == "vscode":
        return [(project / ".vscode" / "mcp.json", "servers")]
    if client == "codex":
        return [(home / ".codex" / "config.toml", None)]
    return []


def _detect_markers(client: str, home: Path, project: Path) -> list:
    """Paths whose existence means *client* is installed.

    Home and project directories always exist, so they never count;
    only client-specific files and directories do.
    """
    if client == "claude":
        return [project / ".mcp.json", home / ".claude.json", home / ".claude"]
    if client == "cursor":
        return [project / ".cursor", home / ".cursor"]
    if client == "vscode":
        return [project / ".vscode"]
    if client == "codex":
        return [home / ".codex"]
    return []


def _detected(client: str, home: Path, project: Path, which=shutil.which) -> bool:
    """True when *client* looks installed on this machine."""
    if any(marker.exists() for marker in _detect_markers(client, home, project)):
        return True
    _name, binaries = CLIENTS[client]
    return any(which(binary) for binary in binaries)


def _backup(path: Path) -> Path:
    """Copy *path* to ``<name>.bak`` (numbered if taken); return it."""
    candidate = path.with_name(path.name + ".bak")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.bak.{counter}")
        counter += 1
    shutil.copy2(path, candidate)
    return candidate


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _plan_json(path: Path, key: str, entry: dict) -> dict:
    """Plan one JSON config: create, update, unchanged or skip."""
    if not path.exists():
        return {"path": path, "action": "create", "data": {key: {SERVER_NAME: entry}}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {
            "path": path,
            "action": "skip",
            "reason": f"cannot parse existing config ({exc}); left untouched",
        }
    if not isinstance(data, dict):
        return {
            "path": path,
            "action": "skip",
            "reason": "existing config is not a JSON object; left untouched",
        }
    servers = data.get(key)
    if servers is not None and not isinstance(servers, dict):
        return {
            "path": path,
            "action": "skip",
            "reason": f'"{key}" is not an object; left untouched',
        }
    if servers and servers.get(SERVER_NAME) == entry:
        return {"path": path, "action": "unchanged"}
    data.setdefault(key, {})[SERVER_NAME] = entry
    return {"path": path, "action": "update", "data": data}


def _plan_toml(path: Path, entry: dict) -> dict:
    """Plan the Codex TOML config (append a table, never rewrite)."""
    table = f"[mcp_servers.{SERVER_NAME}]"
    args = ", ".join(json.dumps(arg) for arg in entry["args"])
    block = f"\n{table}\ncommand = {json.dumps(entry['command'])}\nargs = [{args}]\n"
    if not path.exists():
        return {"path": path, "action": "create", "text": block.lstrip("\n")}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return {
            "path": path,
            "action": "skip",
            "reason": f"cannot read existing config ({exc}); left untouched",
        }
    if table in text:
        return {"path": path, "action": "unchanged"}
    try:
        import tomllib  # type: ignore[import-not-found]

        tomllib.loads(text)
    except ModuleNotFoundError:
        pass  # Python 3.10: append-only is still safe.
    except Exception as exc:  # tomllib.TOMLDecodeError
        return {
            "path": path,
            "action": "skip",
            "reason": f"cannot parse existing config ({exc}); left untouched",
        }
    return {"path": path, "action": "update", "text": text.rstrip("\n") + "\n" + block}


def plan_setup(
    home: Path,
    project: Path,
    store: str | None = None,
    clients: list | None = None,
    which=shutil.which,
) -> list:
    """Return the setup plan: one dict per client config considered.

    Each item: client, display name, path, action (create, update,
    unchanged, skip, not-detected) and the payload to write. With
    *clients* given, those clients are configured even when not
    detected (the user asked for them by name).
    """
    entry = mcp_entry(store)
    wanted = clients or list(CLIENTS)
    plan = []
    for client in wanted:
        display = CLIENTS[client][0]
        if clients is None and not _detected(client, home, project, which=which):
            plan.append(
                {"client": client, "display": display, "action": "not-detected", "path": None}
            )
            continue
        # Configure the first target that exists, else the first one.
        targets = _config_targets(client, home, project)
        chosen = next((t for t in targets if t[0].exists()), targets[0])
        path, key = chosen
        item = _plan_toml(path, entry) if key is None else _plan_json(path, key, entry)
        item.update({"client": client, "display": display})
        plan.append(item)
    return plan


def apply_plan(plan: list, dry_run: bool = False) -> list:
    """Execute *plan* (unless dry_run); returns result dicts.

    Every changed existing file gets a ``.bak`` backup first, named
    in the result so the user can undo by hand.
    """
    results = []
    for item in plan:
        result = {k: item.get(k) for k in ("client", "display", "path", "action", "reason")}
        if item["action"] in ("create", "update") and not dry_run:
            path = item["path"]
            if path.exists():
                result["backup"] = _backup(path)
            if "text" in item:
                _atomic_write(path, item["text"])
            else:
                _atomic_write(path, json.dumps(item["data"], indent=2) + "\n")
        results.append(result)
    return results


def render_results(results: list, dry_run: bool = False) -> str:
    """Human summary of a setup run (or dry-run plan)."""
    lines = []
    for result in results:
        display = result["display"]
        action = result["action"]
        path = result["path"]
        if action == "not-detected":
            lines.append(f"- {display}: not detected, skipped")
        elif action == "unchanged":
            lines.append(f"- {display}: already configured in {path}")
        elif action == "skip":
            lines.append(f"- {display}: skipped {path} - {result.get('reason')}")
        elif dry_run:
            lines.append(f"- {display}: would {action} {path}")
        else:
            backup = result.get("backup")
            suffix = f" (backup: {backup})" if backup else ""
            verb = "created" if action == "create" else "updated"
            lines.append(f"- {display}: {verb} {path}{suffix}")
    return "\n".join(lines)
