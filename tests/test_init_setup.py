"""Zero-friction `init --setup`: MCP client detection and config wiring."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_memory import setup as setup_mod  # noqa: E402


def _run(tmp_path, *argv):
    env = dict(os.environ)
    package_parent = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (package_parent, env.get("PYTHONPATH", "")) if part
    )
    env.pop("AGENT_MEMORY_STORE", None)
    env.pop("AGENT_MEMORY_CONFIG", None)
    return subprocess.run(
        [sys.executable, "-m", "agent_memory", "--store", str(tmp_path / "memory.jsonl"), *argv],
        check=False,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=env,
    )


def _no_binaries(_name):
    return None


def test_detects_only_installed_clients(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    (home / ".cursor").mkdir(parents=True)
    project.mkdir()
    plan = setup_mod.plan_setup(home, project, which=_no_binaries)
    by_client = {item["client"]: item["action"] for item in plan}
    assert by_client["cursor"] == "create"
    assert by_client["claude"] == "not-detected"
    assert by_client["vscode"] == "not-detected"
    assert by_client["codex"] == "not-detected"


def test_binary_on_path_counts_as_installed(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    plan = setup_mod.plan_setup(
        home, project, which=lambda name: "/usr/bin/codex" if name == "codex" else None
    )
    by_client = {item["client"]: item["action"] for item in plan}
    assert by_client["codex"] == "create"


def test_apply_creates_configs_and_is_idempotent(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    clients = ["claude", "cursor", "vscode", "codex"]
    results = setup_mod.apply_plan(setup_mod.plan_setup(home, project, clients=clients))
    assert [r["action"] for r in results] == ["create"] * 4
    claude = json.loads((project / ".mcp.json").read_text())
    assert claude["mcpServers"]["agent-memory"] == {"command": "agent-memory", "args": ["mcp"]}
    vscode = json.loads((project / ".vscode" / "mcp.json").read_text())
    assert vscode["servers"]["agent-memory"]["command"] == "agent-memory"
    codex = (home / ".codex" / "config.toml").read_text()
    assert "[mcp_servers.agent-memory]" in codex
    # Second run: everything already configured, nothing rewritten.
    again = setup_mod.apply_plan(setup_mod.plan_setup(home, project, clients=clients))
    assert [r["action"] for r in again] == ["unchanged"] * 4


def test_existing_config_preserved_with_backup(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    (project / ".cursor").mkdir(parents=True)
    home.mkdir()
    config = project / ".cursor" / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {"other": {"command": "other"}}}))
    results = setup_mod.apply_plan(setup_mod.plan_setup(home, project, clients=["cursor"]))
    assert results[0]["action"] == "update"
    assert Path(results[0]["backup"]).exists()
    data = json.loads(config.read_text())
    assert data["mcpServers"]["other"] == {"command": "other"}
    assert "agent-memory" in data["mcpServers"]


def test_unparseable_config_is_skipped_untouched(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    (project / ".vscode").mkdir(parents=True)
    home.mkdir()
    config = project / ".vscode" / "mcp.json"
    config.write_text('{\n  // a comment makes this JSONC\n  "servers": {}\n}\n')
    results = setup_mod.apply_plan(setup_mod.plan_setup(home, project, clients=["vscode"]))
    assert results[0]["action"] == "skip"
    assert "comment" in config.read_text()


def test_dry_run_writes_nothing(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    plan = setup_mod.plan_setup(home, project, clients=["claude", "codex"])
    setup_mod.apply_plan(plan, dry_run=True)
    assert not (project / ".mcp.json").exists()
    assert not (home / ".codex" / "config.toml").exists()


def test_store_path_embedded_in_entry():
    entry = setup_mod.mcp_entry("/tmp/memory.jsonl")
    assert entry["args"] == ["--store", "/tmp/memory.jsonl", "mcp"]


def test_cli_init_setup_dry_run_and_apply(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    dry = _run(
        tmp_path,
        "init",
        "--setup",
        "--dry-run",
        "--clients",
        "cursor",
        "--home",
        str(home),
        "--project",
        str(project),
    )
    assert dry.returncode == 0, dry.stderr
    assert "would create" in dry.stdout
    assert not (project / ".cursor" / "mcp.json").exists()
    assert not (tmp_path / "memory.jsonl").exists()
    real = _run(
        tmp_path,
        "init",
        "--setup",
        "--clients",
        "cursor",
        "--home",
        str(home),
        "--project",
        str(project),
    )
    assert real.returncode == 0, real.stderr
    assert (project / ".cursor" / "mcp.json").exists()
    assert (tmp_path / "memory.jsonl").exists()


def test_cli_unknown_client_rejected(tmp_path):
    result = _run(tmp_path, "init", "--setup", "--clients", "emacs")
    assert result.returncode == 2
    assert "unknown client" in result.stderr
