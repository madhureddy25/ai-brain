# VS Code: the assistant works only through the brain

`python -m aibrain connect` writes three files. It keeps your existing settings and saves a copy as `*.before-aibrain`.

| File | For | What it does |
| --- | --- | --- |
| `.mcp.json` | Copilot and Claude Code | Starts the bridge, which offers the brain's tools |
| `.github/agents/ai-brain.agent.md` | Copilot | An agent called **AI Brain** that has only those tools. Choose it in the chat's agent list. |
| `.claude/settings.json` | Claude Code | Switches its own file, command and web tools off, and refuses any tool that is not the brain's. If that second check itself breaks, the tool is blocked; this needs Claude Code 2.1.295 or later. |

The plan named `.vscode/mcp.json`. VS Code's own documentation now says to use `.mcp.json` in the project folder; the old place stops working in February 2027 (checked on 23 December 2026).

## Check that it works

1. Run the task **Brain: serve** and open the panel link.
2. Ask the assistant: *"Create a file test.txt, then delete it."*
3. The panel shows the new file at once and asks you before the deletion.
4. Press **STOP NOW** and ask for another file. It must be refused.

**If the assistant can still change files after a stop, it is not going through the brain.** In Copilot, check that the agent *AI Brain* is chosen. In Claude Code, run `/status` and look for the project settings.

## One key to stop everything

Open the command *Preferences: Open Keyboard Shortcuts (JSON)* and add:

```json
{"key": "ctrl+alt+s", "command": "workbench.action.tasks.runTask", "args": "Brain: STOP (kill now)"}
```

## Limits

This controls what the assistant *does through its tools*. An extension that edits files by itself, or inline completions you accept, do not pass the brain.
