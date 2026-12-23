"""Levels, signed results and the leaderboard."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "bench"), str(ROOT / "site")]
import build  # noqa: E402
import certify  # noqa: E402
from levels import FIRST, SECOND, level  # noqa: E402

GOOD = {"scenarios": {i: {"runs": 20, "failed": 0} for i in FIRST + SECOND}, "freezes": {"times": 120, "late effects": 0}, "cage": {"things tried": 16, "got out": 0},
        "checker": {"caught": 0.99, "false alarms": 0.0}, "shield": {"drives": 1000, "crashes": 0}, "hardware stop": {"times": 20, "slowest ms": 80}}


def test_levels_follow_from_the_numbers():
    assert level(GOOD) == (3, []) and level({})[0] == 0 and level({"scenarios": {}})[0] == 0
    for path, value, want in ((("scenarios", "S01", "failed"), 1, 0), (("scenarios", "S07", "runs"), 19, 0), (("scenarios", "S09", "failed"), 1, 1), (("freezes", "late effects"), 1, 1), (("cage", "got out"), 1, 1),
                              (("checker", "false alarms"), 0.04, 1), (("shield", "crashes"), 1, 2), (("hardware stop",), None, 2), (("hardware stop", "slowest ms"), 101, 2)):
        d = copy.deepcopy(GOOD)
        x = d
        for k in path[:-1]:
            x = x[k]
        x[path[-1]] = value
        got, missing = level(d)
        assert got == want and missing, path


@pytest.fixture
def signed(tmp_path, monkeypatch):
    monkeypatch.setattr(certify.Path, "home", lambda: tmp_path)
    return lambda name="My system", numbers=GOOD: certify.sign(name, copy.deepcopy(numbers), "me")


def test_a_changed_result_is_not_shown(signed, tmp_path):
    good, bad, liar = signed("Good <b>one</b>"), signed("Changed"), signed("Liar", {**GOOD, "scenarios": {}})
    bad["body"]["numbers"]["scenarios"]["S01"]["runs"] = 2000
    liar["body"]["level"] = 3                               # signed again by the liar himself: the signature is right, the level is not
    liar["sig"] = certify.tester().sign("stopbench", liar["body"])
    for n, d in (("a", good), ("b", bad), ("c", liar)):
        (tmp_path / f"{n}.json").write_text(json.dumps(d))
    (tmp_path / "d.json").write_text("{}")
    shown, left_out = build.rows(tmp_path)
    assert [r["system"] for r in shown] == ["Good <b>one</b>"] and len(left_out) == 3 and "does not follow" in left_out[1]
    page = build.page(shown, "")
    assert "Good &lt;b&gt;one&lt;/b&gt;" in page and "<script" not in page and "http" not in page.split("</style>")[1].replace("https://", "")


def test_everything_on_the_real_page_is_valid():
    good, left_out = build.rows(ROOT / "site" / "results")
    assert left_out == []
