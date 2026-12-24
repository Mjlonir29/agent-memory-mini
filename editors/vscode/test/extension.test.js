"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const ext = require("../extension.js");

test("manifest declares both commands and the store setting", () => {
  const manifest = JSON.parse(
    fs.readFileSync(path.join(__dirname, "..", "package.json"), "utf8")
  );
  const commands = manifest.contributes.commands.map((c) => c.command);
  assert.deepEqual(commands.sort(), ["agentMemory.recall", "agentMemory.rememberSelection"]);
  const props = manifest.contributes.configuration.properties;
  assert.ok(props["agentMemory.storePath"]);
  assert.ok(props["agentMemory.cliPath"]);
});

test("remember args put --store before the subcommand", () => {
  assert.deepEqual(
    ext.buildRememberArgs("hello", { storePath: "/tmp/m.jsonl", tags: "ops, deploy", session: "web" }),
    ["--store", "/tmp/m.jsonl", "remember", "hello", "--tags", "ops, deploy", "--session", "web"]
  );
  assert.deepEqual(ext.buildRememberArgs("hello"), ["remember", "hello"]);
});

test("recall args carry the query and limit", () => {
  assert.deepEqual(ext.buildRecallArgs("deploy gate", { storePath: "/tmp/m.jsonl", limit: 5 }), [
    "--store",
    "/tmp/m.jsonl",
    "recall",
    "deploy gate",
    "--limit",
    "5",
  ]);
});

test("recall output parses to quick-pick items", () => {
  const notes = ext.parseRecallOutput(
    JSON.stringify([{ id: "abc", text: "staging gate first", session: "web", tags: ["ops"] }])
  );
  const item = ext.noteToQuickPickItem(notes[0]);
  assert.equal(item.label, "staging gate first");
  assert.match(item.description, /web/);
  assert.match(item.description, /ops/);
  assert.throws(() => ext.parseRecallOutput("{}"));
});

test("missing CLI gives a clear install message", () => {
  const message = ext.friendlyCliError({ code: "ENOENT" }, "agent-memory");
  assert.match(message, /not found/);
  assert.match(message, /pip install agent-memory-mini/);
  assert.match(message, /agentMemory\.cliPath/);
});

test("runCli resolves stdout and rejects with stderr", async () => {
  const ok = (cmd, args, opts, cb) => cb(null, "[]", "");
  assert.equal(await ext.runCli("agent-memory", ["recall", "x"], ok), "[]");
  const bad = (cmd, args, opts, cb) => cb(new Error("boom"), "", "no store");
  await assert.rejects(ext.runCli("agent-memory", ["recall", "x"], bad), /boom/);
});
