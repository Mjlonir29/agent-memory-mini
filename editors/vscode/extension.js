"use strict";

// Minimal VS Code extension for agent-memory-mini (issue #276).
// Shells out to the agent-memory CLI; no dependencies. The vscode module
// is required lazily inside activate() so the pure helpers below can be
// unit tested with plain `node --test`.

const { execFile } = require("node:child_process");

function storeArgs(storePath) {
  return storePath && storePath.trim() ? ["--store", storePath.trim()] : [];
}

function buildRememberArgs(text, options = {}) {
  const args = [...storeArgs(options.storePath), "remember", text];
  const tags = (options.tags || "").trim();
  if (tags) args.push("--tags", tags);
  const session = (options.session || "").trim();
  if (session) args.push("--session", session);
  return args;
}

function buildRecallArgs(query, options = {}) {
  const limit = options.limit || 20;
  return [...storeArgs(options.storePath), "recall", query, "--limit", String(limit)];
}

function parseRecallOutput(stdout) {
  const parsed = JSON.parse(stdout);
  if (!Array.isArray(parsed)) throw new Error("recall did not return a list of notes");
  return parsed;
}

function noteToQuickPickItem(note) {
  const text = String(note.text || "").replace(/\s+/g, " ").trim();
  const tags = Array.isArray(note.tags) && note.tags.length ? ` [${note.tags.join(", ")}]` : "";
  return {
    label: text.length > 80 ? `${text.slice(0, 79)}...` : text,
    description: `${note.session || "default"}${tags}`,
    detail: note.timestamp || note.recorded_at || "",
    note,
  };
}

function friendlyCliError(error, cliPath) {
  if (error && error.code === "ENOENT") {
    return (
      `agent-memory CLI not found ("${cliPath}"). Install it with ` +
      "`pip install agent-memory-mini`, or set agentMemory.cliPath to its full path."
    );
  }
  const detail = (error && (error.stderr || error.message)) || "unknown error";
  return `agent-memory CLI failed: ${String(detail).trim()}`;
}

function runCli(cliPath, args, exec = execFile) {
  return new Promise((resolve, reject) => {
    exec(cliPath, args, { encoding: "utf8" }, (error, stdout, stderr) => {
      if (error) {
        error.stderr = stderr;
        reject(error);
      } else {
        resolve(stdout);
      }
    });
  });
}

function settings(vscode) {
  const config = vscode.workspace.getConfiguration("agentMemory");
  return {
    cliPath: config.get("cliPath") || "agent-memory",
    storePath: config.get("storePath") || "",
    session: config.get("session") || "",
  };
}

async function rememberSelection(vscode) {
  const editor = vscode.window.activeTextEditor;
  let text = editor ? editor.document.getText(editor.selection).trim() : "";
  if (!text) {
    text = await vscode.window.showInputBox({
      prompt: "Note text to remember",
      placeHolder: "Deploys go through the staging gate first",
    });
    if (!text || !text.trim()) return;
    text = text.trim();
  }
  const tags = await vscode.window.showInputBox({
    prompt: "Tags, comma-separated (optional)",
    placeHolder: "ops, deploy",
  });
  if (tags === undefined) return; // cancelled
  const { cliPath, storePath, session } = settings(vscode);
  try {
    const stdout = await runCli(cliPath, buildRememberArgs(text, { storePath, session, tags }));
    const record = JSON.parse(stdout);
    vscode.window.showInformationMessage(`Saved note ${record.id} to agent memory.`);
  } catch (error) {
    vscode.window.showErrorMessage(friendlyCliError(error, cliPath));
  }
}

async function recallNotes(vscode) {
  const query = await vscode.window.showInputBox({
    prompt: "Recall notes matching",
    placeHolder: "deploy gate",
  });
  if (!query || !query.trim()) return;
  const { cliPath, storePath } = settings(vscode);
  let notes;
  try {
    notes = parseRecallOutput(await runCli(cliPath, buildRecallArgs(query.trim(), { storePath })));
  } catch (error) {
    vscode.window.showErrorMessage(friendlyCliError(error, cliPath));
    return;
  }
  if (!notes.length) {
    vscode.window.showInformationMessage(`No notes match "${query.trim()}".`);
    return;
  }
  const picked = await vscode.window.showQuickPick(notes.map(noteToQuickPickItem), {
    placeHolder: "Pick a note to open",
    matchOnDescription: true,
  });
  if (!picked) return;
  const doc = await vscode.workspace.openTextDocument({
    content: `${picked.note.text}\n\nid: ${picked.note.id}\nsession: ${picked.note.session || "default"}\ntags: ${(picked.note.tags || []).join(", ")}\n`,
    language: "markdown",
  });
  await vscode.window.showTextDocument(doc, { preview: true });
}

function activate(context) {
  const vscode = require("vscode");
  context.subscriptions.push(
    vscode.commands.registerCommand("agentMemory.rememberSelection", () =>
      rememberSelection(vscode)
    ),
    vscode.commands.registerCommand("agentMemory.recall", () => recallNotes(vscode))
  );
}

function deactivate() {}

module.exports = {
  activate,
  deactivate,
  buildRememberArgs,
  buildRecallArgs,
  parseRecallOutput,
  noteToQuickPickItem,
  friendlyCliError,
  runCli,
};
