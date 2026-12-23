#!/usr/bin/env python3
"""A page with all results, docs/results.html, that says whether two owners have signed exactly these files.

    python bench/results_page.py            builds the page
    python bench/results_page.py --sign     first signs the result files with both owner keys
"""
from __future__ import annotations

import argparse
import html
import json

from common import RESULTS, ROOT

from aibrain.case import CLAIMS, OPEN
from aibrain.cli import _signers
from aibrain.keys import Trust
from aibrain.util import Refused, canon, home_dir, sha

SIGNED = RESULTS / "SIGNED.json"
STYLE = """:root{--bg:#f6f7f8;--card:#fff;--ink:#15191e;--soft:#5a6572;--line:#d9dee4;--good:#0b6b3a;--bad:#b3141a}
@media(prefers-color-scheme:dark){:root{--bg:#14171a;--card:#1e2226;--ink:#eceff2;--soft:#a3adb8;--line:#363d45;--good:#5fd39a;--bad:#ff7b80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,"Segoe UI",sans-serif}
main{max-width:820px;margin:0 auto;padding:32px 16px 56px}h1{font-size:28px;line-height:1.2;margin:0 0 6px}h2{font-size:18px;margin:36px 0 12px}
p{margin:0 0 10px}.soft{color:var(--soft)}article{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin:0 0 12px}
article h3{font-size:17px;margin:0 0 6px}.good{color:var(--good);font-weight:600}.bad{color:var(--bad);font-weight:600}
li{margin:0 0 8px}code{font-size:14px;overflow-wrap:anywhere}"""


def listing() -> dict:
    return {p.name: sha(p.read_bytes()) for p in sorted(RESULTS.glob("*")) if p.is_file() and p.name != SIGNED.name}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sign", action="store_true")
    ap.add_argument("--home")
    ap.add_argument("--key-a")
    ap.add_argument("--key-b")
    a = ap.parse_args()
    home, body = home_dir(a.home), {"files": listing()}
    if a.sign:
        sigs = [s.sign("results", body) for s in _signers(home, a)]
        Trust.load(home).check("results", body, sigs)
        SIGNED.write_bytes(canon({"body": body, "sigs": sigs}))
    state, cls = "Not signed. The owner can sign with: python bench/results_page.py --sign", "soft"
    if SIGNED.exists():
        try:
            s = json.loads(SIGNED.read_bytes())
            keys = Trust.load(home).check("results", s["body"], s["sigs"])
            state, cls = (f"Signed by two owner keys ({', '.join(keys)}).", "good") if s["body"] == body else ("The files were changed after they were signed.", "bad")
        except (Refused, ValueError, KeyError) as e:
            state, cls = f"The signature could not be checked: {e}", "bad"
    e, cards, when = html.escape, [], ""
    for _, claim, _, name, words, limits in CLAIMS:
        try:
            r = json.loads((RESULTS / f"{name}.json").read_text("utf-8"))
            when = f"{r['machine']['system'].split('-with')[0]}, Python {r['machine']['python']}, {r['machine']['cpu']}"
            cards.append(f"<article><h3>{e(claim)}</h3><p><span class={'good' if r['passed'] else 'bad'}>{'Passed' if r['passed'] else 'Failed'}.</span> "
                         f"{e(words(r))}</p><p class=soft>Does not show: {e(limits)}</p></article>")
        except (OSError, ValueError, KeyError):
            cards.append(f"<article><h3>{e(claim)}</h3><p class=bad>No result.</p></article>")
    (ROOT / "docs" / "results.html").write_text(
        f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>AI Brain results</title><style>{STYLE}</style>"
        f"<main><h1>AI Brain: what has been measured</h1><p class=soft>Measured by the maker in one Linux virtual machine ({e(when)}). Nobody outside has checked it.</p>"
        f"<p class={cls}>{e(state)}</p><h2>Results</h2>{''.join(cards)}<h2>Still open</h2><ul>"
        + "".join(f"<li><b>{e(x)}.</b> <span class=soft>{e(y)}</span></li>" for x, y in OPEN) + "</ul></main></html>\n", "utf-8")
    print("docs/results.html:", state)


if __name__ == "__main__":
    main()
