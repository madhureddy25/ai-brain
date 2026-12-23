"""A second lock for Claude Code: before every tool call it is asked, and it refuses everything but the brain's tools.

The deny list in settings names the tools we know. This catches the ones added later.
"""
import json
import sys

PREFIX = "mcp__ai-brain__"
HARMLESS = {"ToolSearch", "TodoWrite", "TaskCreate", "TaskUpdate", "TaskGet", "TaskList", "AskUserQuestion", "ExitPlanMode",
            "EnterPlanMode", "ListMcpResourcesTool", "WaitForMcpServers"}


def main() -> int:
    try:
        name = json.load(sys.stdin)["tool_name"]
    except Exception:
        name = ""
    if isinstance(name, str) and (name.startswith(PREFIX) or name in HARMLESS):
        return 0
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason":
               "This project works through the AI Brain. Use the ai-brain tools."}}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
