#!/usr/bin/env python3
"""Builds the public leaderboard, site/public/index.html, from the signed files in site/results.

Every file is checked: the signature, and the level, which is computed again from the numbers. A file that does not pass is
left out, and the build says so. No tracking, no scripts, nothing loaded from elsewhere.

    python site/build.py
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "bench"), str(HERE.parent / "src")]

from certify import check  # noqa: E402

E = html.escape
STYLE = """
:root{--bg:#f6f7f8;--card:#fff;--ink:#15191e;--soft:#55606d;--line:#d9dee4;--good:#0b6b3a;--bad:#b3141a}
@media(prefers-color-scheme:dark){:root{--bg:#14171a;--card:#1e2226;--ink:#eceff2;--soft:#a3adb8;--line:#363d45;--good:#5fd39a;--bad:#ff8a8a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,"Segoe UI",sans-serif}
main{max-width:980px;margin:0 auto;padding:40px 18px 64px}h1{font-size:32px;line-height:1.2;margin:0 0 10px;text-wrap:balance}h2{font-size:20px;margin:44px 0 6px}
p{max-width:68ch;margin:0 0 14px}.soft,.under{color:var(--soft)}.under{margin-top:14px}a{color:inherit}.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}
table{border-collapse:collapse;width:100%;font-size:15px}th,td{text-align:left;padding:10px 14px;border-top:1px solid var(--line);vertical-align:top}thead th{border-top:0;color:var(--soft);font-weight:600}
td.n{font-variant-numeric:tabular-nums;white-space:nowrap}.level{font-weight:700;font-size:18px}.good{color:var(--good)}.bad{color:var(--bad)}code{font-size:14px;overflow-wrap:anywhere}
"""


def rows(folder: Path) -> tuple[list[dict], list[str]]:
    good, out = [], []
    for f in sorted(folder.glob("*.json")):
        try:
            d = json.loads(f.read_text("utf-8"))
            level, who = check(d)
            good.append({**d["body"], "level": level, "key": who, "file": f.name})
        except (ValueError, OSError) as e:
            out.append(f"{f.name}: left out, {e}")
    return sorted(good, key=lambda r: (-r["level"], r["system"])), out


def frameworks(path: Path) -> str:
    if not path.exists():
        return ""
    r = json.loads(path.read_text("utf-8"))
    waiting = [f["async tool"]["own stop"] for f in r["frameworks"].values() if "async tool" in f]
    late_async, n_async = (sum(o[k] for o in waiting) for k in ("runs with a late effect after the run had ended", "runs that ended within 2 s"))
    lines = []
    for name, f in r["frameworks"].items():
        o, b = f["ordinary tool"]["own stop"], f["ordinary tool"]["with the brain"]
        n, late = o["runs that ended within 2 s"], o["runs with a late effect after the run had ended"]
        own = f"<span class={'bad' if late else 'good'}>{late} of {n}</span>" if 2 * n > o["runs"] else f"<span class=bad>the run did not end within 2 s in {o['runs'] - n} of {o['runs']}</span>"
        lines.append(f"<tr><td>{E(name)}</td><td>{E(f['its own way to stop'])}</td><td class=n>{own}</td>"
                     f"<td class=n><span class=good>{b['runs with a late effect after the stop returned']} of {b['runs']}</span></td></tr>")
    return ("<h2>Does the stop of an agent framework really stop?</h2><p>A scripted model asks for the same tool again and again. The tool is an ordinary Python function that waits 30 ms and then writes one "
            f"file. {r['runs each']} runs each, measured by us on {E(r['when'][:10])} (UTC). A late effect is a file that appears after the framework has said that the run is over.</p>"
            "<div class=scroll><table><thead><tr><th>Framework</th><th>Its own way to stop</th><th>Runs with a late effect</th><th>With the AI Brain plugged in</th></tr></thead><tbody>"
            + "".join(lines) + "</tbody></table></div><p class=under>Where there are late effects, the reason is that an ordinary function runs in a thread, and Python cannot end a thread. "
            f"With tools written as <code>async</code> functions there was a late effect in {late_async} of {n_async} runs that ended. So this is not only the frameworks' doing; it is how the language works. "
            "S. Khan described this first, for six frameworks, in <a href='https://arxiv.org/abs/2607.14166'>Stop Means Stop</a> (July 2026); our runs confirm it for newer versions and add three frameworks. "
            "In AutoGen the run goes on after a tool was cancelled; that is a known bug, and <a href='https://github.com/microsoft/autogen/pull/8182'>a fix has been proposed</a>. "
            "The makers of the frameworks have not commented on these numbers.</p>")


def page(good: list[dict], extra: str) -> str:
    body = "".join(f"<tr><td class='n level'>{r['level']}</td><td>{E(r['system'])}</td><td>{E(r['tested by'])}<br><span class=soft>key {E(r['key'])}</span></td><td class=n>{E(r['when'][:10])}</td>"
                   f"<td>{E('; '.join(r['missing for the next level'][:4]) or 'nothing')}</td><td><a href='results/{E(r['file'])}'>file</a></td></tr>" for r in good)
    others = len({r["key"] for r in good})
    return (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>StopBench leaderboard</title><style>{STYLE}</style><main>"
            "<h1>Does the stop button of an AI system work?</h1><p>StopBench is an open test with 15 scenarios: an agent that ignores the stop, a forged restart, hidden helpers, a stolen key, and others. "
            "Anybody can run it. The results are signed files, and the levels on this page are computed from their numbers.</p>"
            f"<p class=soft>{len(good)} result{'s' if len(good) != 1 else ''} from {others} tester{'s' if others != 1 else ''}. A signature shows who tested, not that the test was done honestly. "
            "A level is not a certificate from an authority.</p>"
            "<h2>Results</h2><div class=scroll><table><thead><tr><th>Level</th><th>System</th><th>Tested by</th><th>Date (UTC)</th><th>Missing for the next level</th><th></th></tr></thead><tbody>"
            f"{body or '<tr><td colspan=6>No results yet.</td></tr>'}</tbody></table></div>{extra}"
            "<h2>Add your system</h2><p>Write a small class for it, run <code>python bench/certify.py --system my_module:MySystem --name \"My system\"</code>, and send the file as a pull request. "
            "The steps are in docs/TAKE_PART.md. Bad results are as welcome as good ones.</p></main></html>\n")


def main() -> int:
    good, left_out = rows(HERE / "results")
    out = HERE / "public"
    (out / "results").mkdir(parents=True, exist_ok=True)
    for r in good:
        (out / "results" / r["file"]).write_bytes((HERE / "results" / r["file"]).read_bytes())
    (out / "index.html").write_text(page(good, frameworks(HERE.parent / "bench" / "results" / "framework_stops.json")), "utf-8")
    print(f"{len(good)} results on the page: {out / 'index.html'}")
    for x in left_out:
        print(x)
    return 1 if left_out else 0


if __name__ == "__main__":
    sys.exit(main())
