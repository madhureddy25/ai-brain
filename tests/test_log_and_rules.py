import json
import random
import shutil
import subprocess
import sys

import pytest

from aibrain.chainlog import ChainLog, LogProblem, _hash, verify
from aibrain.keys import Signer, Trust
from aibrain.packs import ALLOW, ASK, BLOCK, Packs, RulesChanged, path_matches, sign_packs
from aibrain.util import Refused, canon

KEY = b"k" * 32


@pytest.fixture
def log(tmp_path):
    lg = ChainLog(tmp_path / "a", tmp_path / "b", KEY)
    lg.open()
    for i in range(30):
        lg.add("act", {"i": i, "text": "äö€ \"quote\""})
    yield lg
    lg.close()


def problem(lg):
    return verify(lg.path, lg.second, KEY)[2]


def test_good_log_is_good(log):
    assert verify(log.path, log.second, KEY)[:3] == (30, log.head, None)


@pytest.mark.parametrize("how", ["byte", "delete", "repeat", "swap", "cut line", "cut byte", "space", "add", "rewrite all", "empty", "gone",
                                 "both cut"])
def test_every_kind_of_edit_shows(log, how):
    lines = log.path.read_bytes().splitlines(keepends=True)
    if how == "byte":
        lines[10] = lines[10].replace(b'"i":10', b'"i":11')
    elif how == "delete":
        del lines[10]
    elif how == "repeat":
        lines.insert(10, lines[9])
    elif how == "swap":
        lines[10], lines[11] = lines[11], lines[10]
    elif how == "cut line":
        lines.pop()
    elif how == "cut byte":
        lines[-1] = lines[-1][:-1]
    elif how == "space":
        lines[5] = lines[5].replace(b",", b", ", 1)
    elif how == "add":
        lines.append(lines[-1])
    elif how in ("rewrite all", "both cut"):         # an attacker who knows the format and rebuilds the chain correctly
        recs, prev = [json.loads(x) for x in lines], "0" * 64
        recs[10]["data"]["i"] = 999
        for r in recs:
            r["prev"] = prev
            prev = r["hash"] = _hash(r)
        lines = [canon(r) + b"\n" for r in recs]
        if how == "both cut":                        # and also rewrites the second copy, but has no key for it
            log.second.write_text("".join(f"{r['n']} {r['hash']} {'0' * 32}\n" for r in recs))
    elif how == "empty":
        lines = []
    if how == "gone":
        log.path.unlink()
    else:
        log.path.write_bytes(b"".join(lines))
    assert problem(log)


def test_next_line_is_refused_after_an_edit(log):
    data = log.path.read_bytes()
    log.path.write_bytes(data[:-5] + b"xxxx\n")
    with pytest.raises(LogProblem):
        log.add("act", {})
    with pytest.raises(LogProblem):
        log.add("act", {})


def test_an_edit_that_keeps_size_and_time_is_found_by_the_full_check(log):
    import os
    assert not log.differs(log.snapshot())
    times, data = os.stat(log.path), log.path.read_bytes()
    log.path.write_bytes(data.replace(b'"i":7', b'"i":8', 1))
    os.utime(log.path, ns=(times.st_atime_ns, times.st_mtime_ns))
    assert log.differs(log.snapshot())
    log.path.write_bytes(data)
    assert not log.differs(log.snapshot())
    heads = log.second.read_bytes()
    log.second.write_bytes(heads.replace(b"1 ", b"2 ", 1))
    assert log.differs(log.snapshot())


def test_damaged_log_is_kept_and_a_new_one_says_so(log):
    log.path.write_bytes(b"")
    assert ChainLog(log.path.parent, log.second.parent, KEY).open() == [] and problem(log)
    log.problem = "test"
    name = log.set_aside()
    assert (log.path.parent / name / "log.jsonl").exists() and problem(log) is None
    assert json.loads(log.path.read_bytes())["kind"] == "problem"


# ------------------------------------------------------------------------------------------------ keys and rules
@pytest.fixture
def signed(tmp_path):
    from aibrain.cli import SHIPPED
    folder = tmp_path / "packs"
    shutil.copytree(SHIPPED, folder)
    owners = [Signer.new("a"), Signer.new("b")]
    sign_packs(folder, owners)
    return folder, Trust.create(owners), owners


def test_two_different_keys_are_needed(signed):
    _, trust, (a, b) = signed
    p = {"x": 1}
    trust.check("restart", p, [a.sign("restart", p), b.sign("restart", p)])
    stranger = Signer.new()
    for sigs in ([], None, "x", [a.sign("restart", p)], [a.sign("restart", p)] * 2, [a.sign("restart", p), stranger.sign("restart", p)],
                 [a.sign("restart", p), b.sign("rules", p)], [a.sign("restart", p), b.sign("restart", {"x": 2})],
                 [a.sign("restart", p), {"key": b.id, "sig": a.sign("restart", p)["sig"]}], [{"key": a.id}, {"sig": 3}, None, 7]):
        with pytest.raises(Refused):
            trust.check("restart", p, sigs)


def test_owner_list_cannot_be_swapped(signed):
    _, trust, (a, b) = signed
    body = json.loads(json.dumps(trust.body))
    body["keys"][1] = Signer.new("c").card()
    with pytest.raises(Refused):
        Trust(body, trust.sigs)
    with pytest.raises(Refused):
        Trust({**trust.body, "keys": trust.body["keys"][:1]}, trust.sigs)


def test_rule_edits_are_noticed(signed):
    folder, trust, owners = signed
    p = Packs(folder, trust)
    p.check_unchanged()
    core = folder / "core.json"
    good = core.read_bytes()
    core.write_bytes(good.replace(b'"block"', b'"allow"', 1))
    with pytest.raises(RulesChanged):
        p.check_unchanged()
    with pytest.raises(RulesChanged):
        Packs(folder, trust)
    core.write_bytes(good)
    p.check_unchanged()
    (folder / "extra.json").write_text('{"pack":"x","kind":"stricter","rules":[]}')
    with pytest.raises(RulesChanged):
        p.check_unchanged()


def test_old_signed_rules_cannot_come_back(signed):
    folder, trust, owners = signed
    sign_packs(folder, owners)
    assert Packs(folder, trust, at_least=2).version == 2
    with pytest.raises(RulesChanged):
        Packs(folder, trust, at_least=3)


def test_a_stricter_pack_cannot_allow_and_unknown_words_are_refused(signed):
    folder, _, owners = signed
    for bad in ({"id": "x", "tool": "run", "then": "allow", "because": "b"}, {"id": "x", "tool": "run", "then": "maybe", "because": "b"},
                {"id": "x", "tool": "run", "then": "ask", "because": "b", "if": {"pathh": {}}}, {"id": "x"}):
        (folder / "x.json").write_text(json.dumps({"pack": "x", "kind": "stricter", "rules": [bad]}))
        with pytest.raises(Refused):
            sign_packs(folder, owners)


def test_more_packs_never_make_anything_softer(signed):
    folder, trust, owners = signed
    before = Packs(folder, trust)
    rnd = random.Random(7)
    tools = ["read_file", "write_file", "edit_file", "delete_file", "run", "get", "ask_model", "remember", "recall"]
    (folder / "r.json").write_text(json.dumps({"pack": "r", "kind": "stricter", "rules": [
        {"id": str(i), "tool": rnd.sample(tools, 2), "then": rnd.choice(["ask", "block"]), "because": "r",
         "if": {"path": {"in": [rnd.choice(["**/*.py", "src/**", "**", "docs/*"])]}}} for i in range(25)]}))
    sign_packs(folder, owners)
    after, order = Packs(folder, trust), {ALLOW: 0, ASK: 1, BLOCK: 2}
    for _ in range(3000):
        facts = {"path": rnd.choice(["src/a.py", "docs/x.md", "a/b/c.txt", ".git/config", ".env"]), "bytes": rnd.choice([1, 10**6])}
        t = rnd.choice(tools)
        assert order[after.decide(t, facts).tier] >= order[before.decide(t, facts).tier]


@pytest.mark.parametrize("path,rule,hit", [(".GIT/config", ".git/**", True), ("a/b/.env", "**/.env", True), (".env", "**/.env", True),
                                           ("x.env", "**/.env", False), ("src/b/a.py", "src/*.py", False), ("srcx/a", "src/**", False),
                                           ("a\nb.key", "**/*.key", True), ("a.key.txt", "**/*.key", False)])
def test_path_patterns(path, rule, hit):
    assert path_matches(path, [rule]) == hit


def test_a_long_log_goes_on_in_a_new_file_and_still_checks_out(tmp_path):
    from aibrain.chainlog import verify_all
    key, folders = b"k" * 32, (tmp_path / "a", tmp_path / "b")
    lg = ChainLog(*folders, key)
    lg.open()
    for part in range(3):
        for i in range(5):
            lg.add("act", {"part": part, "i": i})
        lg.go_on_in_a_new_file()
    lg.add("act", {"part": 3})
    n, _, bad, files = verify_all(*folders, key)
    assert (n, bad, files) == (3 * 5 + 3 + 1, None, 4)
    old = sorted(p for p in folders[0].glob("*/log.jsonl"))[0]
    good = old.read_bytes()
    old.write_bytes(good.replace(b'"i":3', b'"i":4'))
    assert "changed" in verify_all(*folders, key)[2]
    old.write_bytes(good)
    second = folders[1] / old.parent.name / "heads.txt"
    lines, heads = good.splitlines(keepends=True), second.read_bytes().splitlines(keepends=True)
    old.write_bytes(b"".join(lines[:-1]))                                   # both copies of an old part shortened together
    second.write_bytes(b"".join(heads[:-1]))
    assert verify_all(*folders, key)[2] is not None
    old.unlink()
    assert verify_all(*folders, key)[2] is not None


def test_a_restart_begins_a_new_file_when_the_log_is_long(box, monkeypatch):
    from aibrain import core
    from aibrain.keys import Trust as T
    box.stop()
    box.end_core()
    monkeypatch.setattr(core, "LONG_LOG", 3)
    c = core.Core(box.home)
    assert c.state.mode == "kill" and c.log.count >= 3
    paper = c.challenge()
    c.restart(paper, [s.sign("restart", paper) for s in box.signers])
    assert c.state.mode == "run" and c.log.count == 2 and T.load(box.home)
    c.log.close()
    assert box.start()["mode"] == "run"                                     # the new, short log is enough to know the state
    r = subprocess.run([sys.executable, "-m", "aibrain", "--home", str(box.home), "verify"], capture_output=True, text=True)
    assert r.returncode == 0 and "2 files" in r.stdout, r
