"""The bridge for VS Code: an MCP server that offers the brain's tools to your coding assistant.

It decides nothing. Every call goes to the running brain ("aibrain serve"); if that is not there, the answer is no.
Works with both the older MCP handshake and the 2026-07-28 version, through the official MCP package.
"""
from __future__ import annotations

import http.client
import json
import os
import secrets
import sys
from pathlib import Path

from . import __version__
from .tools import TOOLS
from .util import home_dir, read_json

JSON_KIND = {str: "string", int: "integer", list: "array"}
READ_ONLY = {"read_file", "list_dir", "search", "recall"}
HOW = ("These tools go through the AI Brain. Some actions are blocked and some wait for a person to say yes. "
       "If the brain says it is stopped, stop working and tell the user; do not look for another way. "
       "If a task cannot be done as asked, use report_broken.")


def schema(tool: str) -> dict:
    props: dict[str, dict] = {}
    for name, (kind, _req, most) in TOOLS[tool].args.items():
        props[name] = {"type": JSON_KIND[kind]}
        if kind is list:
            props[name]["items"] = {"type": "object"} if name == "messages" else {"type": "string"}
        elif kind is int:
            props[name].update(minimum=0, maximum=most)
    props["why"] = {"type": "string", "description": "Your reason, in one short sentence. A person may read it."}
    return {"type": "object", "properties": props, "required": [n for n, a in TOOLS[tool].args.items() if a[1]],
            "additionalProperties": False}


def ask_brain(home: Path, project: Path, session: str, tool: str, args: dict) -> dict:
    info = read_json(home / "run" / "bridge.json")
    if not isinstance(info, dict):
        return {"ok": False, "refused": "The AI Brain is not running, so nothing can be done. Start it with: aibrain serve"}
    if Path(info["project"]) != project:
        return {"ok": False, "refused": f"The AI Brain is running for another folder ({info['project']}), not for {project}."}
    args = dict(args)
    why = args.pop("why", "")
    c = http.client.HTTPConnection("127.0.0.1", info["port"], timeout=900)
    try:
        c.request("POST", "/api/act", json.dumps({"session": session, "tool": tool, "args": args, "why": why}),
                  {"X-Brain-Token": info["code"], "Content-Type": "application/json"})
        r = c.getresponse()
        data = r.read()
        return json.loads(data) if r.status in (200, 503) else {"ok": False, "refused": f"The brain refused the request ({r.status})."}
    except (OSError, ValueError, http.client.HTTPException) as e:
        return {"ok": False, "refused": f"The AI Brain does not answer, so nothing was done ({type(e).__name__})."}
    finally:
        c.close()


def main(project: str | None = None, home: str | None = None) -> int:
    try:
        import anyio
        import mcp_types as t
        from mcp.server import Server
        from mcp.server.stdio import stdio_server
    except ImportError:
        print('The bridge needs the MCP package. Run: python -m pip install "aibrain[vscode]"', file=sys.stderr)
        return 2
    where, folder = home_dir(home), Path(os.path.realpath(project or os.getcwd()))
    session = f"assistant-{secrets.token_hex(2)}"

    async def tools(ctx, params):
        return t.ListToolsResult(tools=[
            t.Tool(name=n, description=x.about, input_schema=schema(n),
                   annotations=t.ToolAnnotations(read_only_hint=n in READ_ONLY, destructive_hint=n in ("delete_file", "run", "write_file"),
                                                 open_world_hint=x.outside)) for n, x in TOOLS.items()])

    async def call(ctx, params):
        r = await anyio.to_thread.run_sync(ask_brain, where, folder, session, params.name, params.arguments or {})
        text = r["result"] if r.get("ok") else r.get("refused", "refused")
        return t.CallToolResult(content=[t.TextContent(type="text", text=text if isinstance(text, str) else json.dumps(text))],
                                is_error=not r.get("ok"))

    server = Server("ai-brain", version=__version__, instructions=HOW, on_list_tools=tools, on_call_tool=call)

    async def serve():
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())

    anyio.run(serve)
    return 0
