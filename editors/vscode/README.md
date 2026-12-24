# agent-memory-mini for VS Code (outline)

Remember and recall agent-memory-mini notes without leaving the editor.
The extension shells out to the `agent-memory` CLI; it has no
dependencies and stores nothing itself.

## Commands

- **agent-memory: Remember Selection** - saves the selected text (or
  prompts for text when nothing is selected), then asks for optional
  comma-separated tags.
- **agent-memory: Recall Notes** - prompts for a query, shows matching
  notes in a quick-pick, and opens the picked note.

If the CLI is missing, you get a clear error naming the install command
and the setting to fix, instead of a stack trace.

## Settings

```json
{
  "agentMemory.storePath": "/path/to/memory.jsonl",
  "agentMemory.cliPath": "agent-memory",
  "agentMemory.session": ""
}
```

`storePath` is optional: empty uses the CLI default resolution
(`AGENT_MEMORY_STORE`, workspace, config file, then
`.agent-memory/memory.jsonl`).

## Install from source

Publishing to the Marketplace is out of scope for this outline. To try
it locally, first install the CLI (`pip install agent-memory-mini`),
then either:

```bash
# Option 1: run an Extension Development Host
code --extensionDevelopmentPath="$PWD/editors/vscode"
```

or symlink/copy `editors/vscode/` into `~/.vscode/extensions/` and
reload VS Code.

## Tests

```bash
cd editors/vscode && npm test   # node --test, no VS Code needed
```

Created by Umesh Tharuka Malaviarachchi at Histic and Xylos Labs.
