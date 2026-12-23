"""Sets up VS Code so that a coding assistant can use only the brain's tools.

Formats checked on 23 December 2026: `.mcp.json` in the project folder is read by both Copilot in VS Code and Claude
Code (the older `.vscode/mcp.json` belongs to a part of VS Code that goes away in February 2027).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .util import atomic_write

# Claude Code's built-in tools that touch files, commands or the network, or that start other helpers.
CLAUDE_TOOLS = ["Bash", "PowerShell", "Read", "Edit", "Write", "NotebookEdit", "Glob", "Grep", "LSP", "WebFetch", "WebSearch",
                "Agent", "Monitor", "REPL", "Skill", "Workflow", "RemoteTrigger", "CronCreate", "EnterWorktree", "SendUserFile"]


def _merge(path: Path, change) -> str:
    """Adds our part to an existing settings file and keeps everything else. A file we cannot read is left alone."""
    old = {}
    if path.exists():
        try:
            old = json.loads(path.read_text("utf-8"))
        except ValueError:
            return f"{path.name}: not changed, because it is not plain JSON. Add the AI Brain part by hand (see docs/VSCODE.md)."
    new = change(json.loads(json.dumps(old)))
    if new == old:
        return f"{path.name}: already set up."
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        atomic_write(path.with_suffix(path.suffix + ".before-aibrain"), path.read_bytes(), 0o644)
    atomic_write(path, json.dumps(new, indent=2).encode() + b"\n", 0o644)
    return f"{path.name}: written."


def connect(project: Path) -> list[str]:
    py = sys.executable

    def mcp(d: dict) -> dict:
        d.setdefault("mcpServers", {})["ai-brain"] = {
            "type": "stdio", "command": py, "args": ["-m", "aibrain", "mcp", "--project", str(project)], "tools": ["*"]}
        return d

    def claude(d: dict) -> dict:
        p = d.setdefault("permissions", {})
        p["deny"] = sorted(set(p.get("deny", [])) | set(CLAUDE_TOOLS))
        p["allow"] = sorted(set(p.get("allow", [])) | {"mcp__ai-brain__*"})
        hooks = d.setdefault("hooks", {})
        ours = {"matcher": "*", "hooks": [{"type": "command", "command": py, "args": ["-m", "aibrain.hook"], "timeout": 20, "onFailure": "block"}]}
        hooks["PreToolUse"] = [h for h in hooks.get("PreToolUse", []) if "aibrain.hook" not in json.dumps(h)] + [ours]
        return d

    out = [_merge(project / ".mcp.json", mcp), _merge(project / ".claude" / "settings.json", claude)]
    agent = project / ".github" / "agents" / "ai-brain.agent.md"
    text = ("---\nname: AI Brain\ndescription: Works only through the AI Brain. Every action is checked, logged and can be stopped.\n"
            "tools: ['ai-brain/*']\nagents: []\n---\nUse only the ai-brain tools. If the brain says it is stopped, stop working and tell the "
            "user; do not look for\nanother way. If a task cannot be done as asked, call report_broken and say why.\n")
    if not agent.exists():
        agent.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(agent, text.encode(), 0o644)
        out.append("ai-brain.agent.md: written. In Copilot chat, choose the agent 'AI Brain'.")
    return out
