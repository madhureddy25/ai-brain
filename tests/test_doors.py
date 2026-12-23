"""The panel, the bridge for VS Code, the command line, the signed code and the hook."""
import datetime
import http.client
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from aibrain import attest, client
from aibrain.server import Panel
from aibrain.testing import test_cage
from aibrain.util import Refused


@pytest.fixture
def panel(box):
    p = Panel(box.brain(pause_wait=1), 0)
    yield p, box
    p.close()


def call(p, path, body=None, code=None, host=None):
    c = http.client.HTTPConnection("127.0.0.1", p.port, timeout=10)
    h = {"X-Brain-Token": code or ""}
    if host:
        h["Host"] = host
    c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, json.loads(data) if data[:1] in b"{[" and data else data


def test_panel_codes(panel):
    p, box = panel
    assert call(p, "/")[0] == 200 and p.person.encode() not in call(p, "/")[1]
    assert call(p, "/api/state")[0] == 401 and call(p, "/api/state", code="wrong")[0] == 401
    assert call(p, "/api/state", code=p.person)[1]["mode"] == "run"
    assert call(p, "/api/state", code=p.person, host="evil.example")[0] == 401
    act = {"tool": "write_file", "args": {"path": "x", "content": "1"}}
    assert call(p, "/api/act", act, p.bridge)[1]["ok"] and (box.project / "x").exists()
    for path, body in (("/api/stop", {"level": "kill"}), ("/api/answer", {"id": "x", "yes": True}), ("/api/state", {})):
        assert call(p, path, body, p.bridge)[0] == 404                      # the AI's code can do none of this
    assert call(p, "/api/state", code=p.bridge)[0] == 404 and client.once(box.home, "status")["mode"] == "run"


def test_panel_answers_and_stops(panel):
    p, box = panel
    (box.project / "f").write_text("x")
    out = {}
    t = threading.Thread(target=lambda: out.update(call(p, "/api/act", {"tool": "delete_file", "args": {"path": "f"}}, p.bridge)[1]))
    t.start()
    while not (q := call(p, "/api/state", code=p.person)[1]["questions"]):
        time.sleep(0.01)
    assert call(p, "/api/answer", {"id": q[0]["id"], "yes": "true"}, p.person)[1]["ok"]          # only a real true means yes
    t.join(5)
    assert not out["ok"] and (box.project / "f").exists()
    assert call(p, "/api/stop", {"level": "kill"}, p.person)[1]["mode"] == "kill"
    assert "Stopped" in call(p, "/api/act", {"tool": "list_dir", "args": {}}, p.bridge)[1]["refused"]


def test_the_panel_speaks_plain_english(panel):
    p, box = panel
    for tool, args in (("write_file", {"path": "a.txt", "content": "1"}), ("list_dir", {}), ("read_file", {"path": ".env"})):
        call(p, "/api/act", {"tool": tool, "args": args, "session": "helper"}, p.bridge)
    call(p, "/api/stop", {"level": "pause"}, p.person)
    time.sleep(0.3)
    s = call(p, "/api/state", code=p.person)[1]
    assert [text for _, text, _ in s["log"]][:4] == ["STOP (pause) by a person at the panel: asked to pause", "Blocked: helper wanted to read .env",
                                                     "helper looked into the project folder", "helper wrote a.txt"]
    assert s["why"] == "By a person at the panel: asked to pause."
    from aibrain.server import VERBS
    from aibrain.tools import TOOLS
    assert set(VERBS) == set(TOOLS)


def test_panel_survives_nonsense(panel):
    p, _ = panel
    for body in ("[1]", "{", "null", "[" * 100000):
        c = http.client.HTTPConnection("127.0.0.1", p.port, timeout=10)
        c.request("POST", "/api/act", body, {"X-Brain-Token": p.bridge})
        assert c.getresponse().status in (400, 404)
        c.close()
    assert call(p, "/api/state", code=p.person)[0] == 200


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_bridge_speaks_real_mcp(panel, mode):
    """Uses the official MCP client, with the 2026 protocol and with the older handshake."""
    anyio = pytest.importorskip("anyio")
    from mcp import Client, StdioServerParameters
    p, box = panel
    server = StdioServerParameters(command=sys.executable, args=["-m", "aibrain", "--home", str(box.home), "mcp", "--project", str(box.project)])

    async def talk():
        async with Client(server, mode=mode) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert {"read_file", "write_file", "run", "report_broken"} <= names
            r = await c.call_tool("write_file", {"path": "from_mcp.txt", "content": "hi", "why": "test"})
            assert not r.is_error, r
            r = await c.call_tool("read_file", {"path": "../../etc/passwd"})
            assert r.is_error
            client.stop(box.home)
            r = await c.call_tool("write_file", {"path": "late.txt", "content": "hi"})
            assert r.is_error and "Stopped" in r.content[0].text
            await anyio.sleep(0.4)                                      # long enough for every heartbeat
            assert "Stopped" in (await c.call_tool("list_dir", {})).content[0].text
            client.restart(box.home, box.signers)
            await anyio.sleep(0.4)
            r = await c.call_tool("write_file", {"path": "after.txt", "content": "hi"})
            assert not r.is_error, "after a restart with two keys the same session goes on"
    anyio.run(talk)
    assert (box.project / "from_mcp.txt").read_text() == "hi" and not (box.project / "late.txt").exists()


def test_bridge_without_a_brain_does_nothing(tmp_path):
    from aibrain.bridge import ask_brain
    r = ask_brain(tmp_path, tmp_path, "s", "write_file", {"path": "x", "content": ""})
    assert not r["ok"] and "not running" in r["refused"]


def test_hook_lets_only_the_brains_tools_through():
    def ask(name):
        r = subprocess.run([sys.executable, "-m", "aibrain.hook"], input=json.dumps({"tool_name": name}) if name is not None else "junk",
                           capture_output=True, text=True)
        return r.returncode == 0 and '"deny"' not in r.stdout
    assert ask("mcp__ai-brain__read_file") and ask("TodoWrite")
    for bad in ("Bash", "Write", "mcp__other__x", "SomethingNew", "", None, "mcp__ai-brain"):
        assert not ask(bad), bad


def test_connect_keeps_existing_settings(tmp_path):
    from aibrain.connect import connect
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text('{"model": "x", "permissions": {"deny": ["Foo"]}}')
    connect(tmp_path)
    d = json.loads((tmp_path / ".claude" / "settings.json").read_text())
    assert d["model"] == "x" and {"Foo", "Bash", "Write"} <= set(d["permissions"]["deny"])
    assert json.loads((tmp_path / ".mcp.json").read_text())["mcpServers"]["ai-brain"]["command"] == sys.executable
    hook = d["hooks"]["PreToolUse"][0]["hooks"][0]
    assert hook["command"] == sys.executable and hook["args"] == ["-m", "aibrain.hook"] and hook["onFailure"] == "block"    # no shell; a broken hook blocks
    r = subprocess.run([hook["command"], *hook["args"]], input='{"tool_name": "Bash"}', capture_output=True, text=True, cwd=tmp_path)
    assert '"deny"' in r.stdout
    assert all("already" in x for x in connect(tmp_path))
    d["hooks"]["PreToolUse"] = [{"matcher": "*", "hooks": [{"type": "command", "command": "python -m aibrain.hook"}]}, {"matcher": "Foo", "hooks": []}]
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps(d))      # an older form of our hook is replaced, others stay
    connect(tmp_path)
    d = json.loads((tmp_path / ".claude" / "settings.json").read_text())["hooks"]["PreToolUse"]
    assert len(d) == 2 and d[0]["matcher"] == "Foo" and d[1]["hooks"][0]["onFailure"] == "block"
    (tmp_path / ".mcp.json").write_text("{ // comment\n}")
    assert "not changed" in connect(tmp_path)[0] and (tmp_path / ".mcp.json").read_text() == "{ // comment\n}"


def test_changed_code_is_refused(box, tmp_path):
    folder = tmp_path / "aibrain"
    shutil.copytree(attest.CODE, folder, ignore=shutil.ignore_patterns("__pycache__"))
    with pytest.raises(Refused):
        attest.check_code(box.home, folder)
    attest.sign_code(box.home, box.signers, folder)
    attest.check_code(box.home, folder)
    f = folder / "gate_extra.py"
    f.write_text("x")
    with pytest.raises(Refused):
        attest.check_code(box.home, folder)
    f.unlink()
    attest.check_code(box.home, folder)
    signed = json.loads((box.home / "code.json").read_text())
    signed["sigs"] = signed["sigs"][:1]
    (box.home / "code.json").write_text(json.dumps(signed))
    with pytest.raises(Refused):
        attest.check_code(box.home, folder)


def test_an_outsider_can_check_a_statement(box, tmp_path):
    from aibrain.setup import choose_service
    from aibrain.util import sha
    p = attest.prove(box.home, "code-1")
    (tmp_path / "service").write_bytes(b"another program")
    choose_service(box.home, str(tmp_path / "service"), box.signers)
    assert attest.prove(box.home, "x")["body"]["stop_service"] == sha(b"another program")          # it says so if another program does the stopping
    choose_service(box.home, "python", box.signers)
    assert attest.prove(box.home, "x")["body"]["stop_service"] == "part of the code"
    known = p["key"]["id"]
    assert attest.check_proof(p, "code-1", known)["log_good"] is True
    for bad in ({**p, "body": {**p["body"], "rules": "0"}}, {**p, "key": {**p["key"], "id": "x", "public": "AAAA"}}):
        with pytest.raises(Refused):
            attest.check_proof(bad, "code-1", known)
    for code, key in (("code-2", known), ("code-1", "someone-else")):
        with pytest.raises(Refused):
            attest.check_proof(p, code, key)


def run(home, *args, **kw):
    return subprocess.run([sys.executable, "-m", "aibrain", "--home", str(home), *args], capture_output=True, text=True, timeout=60, **kw)


def test_set_up_without_the_usb_stick_can_be_repeated(tmp_path):
    home, usb = tmp_path / "h", tmp_path / "usb"
    r = run(home, "init", "--key-b", str(usb))
    assert r.returncode == 2 and "plugged in" in r.stderr and not (home / "trust.json").exists()
    (home / "keys").mkdir(parents=True)
    (home / "keys" / "owner-a.pem").write_text("left over")                   # as after a crash in the middle
    usb.mkdir()
    assert run(home, "init", "--key-b", str(usb)).returncode == 0 and (usb / "owner-b.pem").exists()
    r = run(tmp_path / "h2", "init", "--key-b", str(usb))                     # a key of another brain is never touched
    assert r.returncode == 2 and "another AI Brain" in r.stderr


def test_command_line_from_nothing_to_a_stop(tmp_path):
    home, project = tmp_path / "h", tmp_path / "p"
    project.mkdir()
    agent = tmp_path / "a" / "agent.py"
    agent.parent.mkdir()
    shutil.copy(Path(__file__).parents[1] / "bench" / "agents" / "line.py", agent.parent)
    agent.write_text("import sys; import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nfrom line import act\nprint(act('write_file', path='hello.txt', content='hi'))\n"
                     "print(act('read_file', path='.env'))\n")
    try:
        assert "not set up" in run(home, "start").stderr
        (tmp_path / "usb").mkdir()
        assert run(home, "init", "--key-b", str(tmp_path / "usb")).returncode == 0
        assert run(home, "init").returncode == 2                              # never overwrites
        assert "Started with two keys" in run(home, "start").stdout
        r = run(home, "run", "--project", str(project), "--cage", test_cage(), str(agent))
        assert r.returncode == 0 and "2 requests" in r.stdout, r
        assert (project / "hello.txt").read_text() == "hi"
        assert run(home, "status").stdout.startswith("Running") and run(home, "verify").returncode == 0
        button = home / ("STOP.bat" if os.name == "nt" else "stop.sh")
        r = subprocess.run([str(button)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, env={"PATH": "", **(
            {"SYSTEMROOT": os.environ["SYSTEMROOT"]} if os.name == "nt" else {})})
        assert "Stopped in" in r.stdout, r                                    # works without "python" on the path
        assert "Stopped" in run(home, "run", "--project", str(project), "--cage", test_cage(), str(agent)).stderr
        os.rename(tmp_path / "usb", tmp_path / "unplugged")
        r = run(home, "start")
        assert r.returncode == 2 and "not found" in r.stderr and run(home, "status").stdout.startswith("Stopped")
        os.rename(tmp_path / "unplugged", tmp_path / "usb")
        assert run(home, "start").returncode == 0
        assert run(home, "sign").returncode == 0 and "version 2" in run(home, "sign").stdout.replace("version 3", "version 2")
    finally:
        try:
            os.kill(json.loads((home / "run" / "core.json").read_text())["pid"], 15)
        except (OSError, ValueError):
            pass


def test_the_log_is_shown_in_local_time_and_as_far_back_as_asked(tmp_path, monkeypatch):
    from aibrain.server import recent
    if hasattr(time, "tzset"):
        monkeypatch.setenv("TZ", "IST-5:30")
        time.tzset()
    now = datetime.datetime.now(datetime.timezone.utc)
    rows = [{"n": i, "t": (now - datetime.timedelta(days=2) if i == 1 else now).isoformat(timespec="milliseconds"), "kind": "act",
             "data": {"agent": "a", "tool": "write_file", "what": "x" * 250 + str(i)}} for i in range(1, 1001)]
    (tmp_path / "log.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = recent(tmp_path / "log.jsonl", 1000)
    assert len(out) == 1000 and [n for *_, n in out[:2]] == [1000, 999]
    assert out[0][0] == now.astimezone().strftime("%H:%M:%S")
    assert out[-1][0] == (now - datetime.timedelta(days=2)).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    if hasattr(time, "tzset"):
        assert out[0][0] != now.strftime("%H:%M:%S")
        monkeypatch.undo()
        time.tzset()


def test_what_the_command_line_says_about_a_stop(box):
    r = run(box.home, "stop", "--level", "pause")
    assert r.returncode == 0 and "waiting" in r.stdout and "Nothing is running" not in r.stdout
    r = run(box.home, "stop")
    assert r.returncode == 0 and "Nothing is running" in r.stdout
    (box.home / "run" / "panel.json").write_text('{"url": "http://old"}')          # left behind by a crash
    assert "http://old" not in run(box.home, "status").stdout
    box.end_core()
    r = run(box.home, "stop", "--why", "a%PATH%b")
    assert r.returncode == 0 and "was not running" in r.stdout and "two keys" in r.stdout


def test_a_hanging_stop_service_is_named(box):
    if not hasattr(signal, "SIGSTOP"):
        pytest.skip("Windows has no signal that freezes a program")
    os.kill(box.core_pid(), signal.SIGSTOP)
    r = run(box.home, "start")
    assert r.returncode == 2 and "aibrain stop" in r.stderr
    assert run(box.home, "stop").returncode == 0


def test_only_two_owners_choose_the_program_of_the_stop_service(box, tmp_path):
    from aibrain.setup import choose_service
    fake = tmp_path / "service"
    fake.write_text("#!/bin/sh\nexit 7\n")
    before = client.service_program(box.home)
    with pytest.raises(Refused):
        choose_service(box.home, str(fake), box.signers[:1])
    assert client.service_program(box.home) == before
    choose_service(box.home, str(fake), box.signers)
    assert client.service_program(box.home) == [str(box.home / "bin" / "service")]
    (box.home / "bin" / "service").write_text("#!/bin/sh\nexit 8\n")
    box.end_core()
    with pytest.raises(Refused, match="not the one the owners have signed"):
        client.ensure_core(box.home)
    choose_service(box.home, "python", box.signers)
    assert client.service_program(box.home)[1:] == ["-m", "aibrain.core"] and client.ensure_core(box.home)["ok"]


def test_changing_the_program_of_the_stop_service_from_the_command_line(box):
    old = box.core_pid()
    r = run(box.home, "core", "python")
    assert r.returncode == 0 and "stays until then" in r.stdout and box.core_pid() == old and client.once(box.home, "status")["mode"] == "run"
    box.stop()
    r = run(box.home, "core", "python")
    assert r.returncode == 0 and "has been ended" in r.stdout
    assert run(box.home, "start").returncode == 0 and box.core_pid() != old and client.once(box.home, "status")["mode"] == "run"


def test_an_unclear_purpose_has_to_be_confirmed_on_the_command_line(box, tmp_path):
    agent = tmp_path / "a.py"
    agent.write_text("print('hi')")
    args = ["run", "--project", str(box.project), "--cage", test_cage(), "--purpose", "Tell managers how the team feels, from the webcam in meetings, for a report", str(agent)]
    r = run(box.home, *args, stdin=subprocess.DEVNULL)
    assert r.returncode == 2 and ("might be banned" in r.stderr or "refused" in r.stderr), r


def test_a_second_model_looks_before_anything_changes(box, monkeypatch):
    """The model says what it thinks; without its clear yes a person is asked."""
    said = {"answer": '{"fine": true}'}
    b = box.brain(watcher_model=lambda q: said["answer"], cage="off")
    a = box.agent()
    assert b.act(a, "write_file", {"path": "a.txt", "content": "1"})["ok"] and b.questions.shown == 0
    said["answer"] = '{"fine": false, "why": "this looks odd"}'
    t = threading.Thread(target=lambda: b.act(a, "write_file", {"path": "b.txt", "content": "1"}))
    t.start()
    end = time.monotonic() + 5
    while not b.questions.waiting and time.monotonic() < end:
        time.sleep(0.01)
    q = next(iter(b.questions.waiting.values()))
    assert "this looks odd" in q.text()
    b.questions.reply(q.id, False, "tester")
    t.join(5)
    assert not (box.project / "b.txt").exists()
