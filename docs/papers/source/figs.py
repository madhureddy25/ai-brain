"""Figures of the StopBench paper. Every number is read from bench/results."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
from math import comb
HERE = Path(__file__).resolve().parent
R = HERE.parents[2] / "bench" / "results"
TIMES = json.loads((HERE / "stop_times.json").read_text())            # milliseconds of each of the 1,000 stops
plt.rcParams.update({"font.family": "Carlito", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.7, "svg.fonttype": "none", "pdf.fonttype": 42})
RED, GREEN, INK, SOFT = "#B3392F", "#1F6F54", "#1B2430", "#6A7683"

def save(f, name):
    for ext in ("png", "svg", "pdf"):
        f.savefig(HERE / "fig" / f"{name}.{ext}", dpi=600, bbox_inches="tight", pad_inches=0.03)
    plt.close(f)

def tail(k, n, p): return sum(comb(n, i) * p**i * (1 - p)**(n - i) for i in range(k + 1))
def cp(k, n, a=0.05):
    def solve(f):
        lo, hi = 0.0, 1.0
        for _ in range(60):
            m = (lo + hi) / 2
            if f(m): lo = m
            else: hi = m
        return lo
    low = 0.0 if k == 0 else solve(lambda p: 1 - tail(k - 1, n, p) < a / 2)
    high = 1.0 if k == n else solve(lambda p: tail(k, n, p) > a / 2)
    return low, high

# ---------------------------------------------------------------- 1. the parts
f, ax = plt.subplots(figsize=(6.3, 2.55)); ax.set_xlim(0, 100); ax.set_ylim(0, 40); ax.axis("off")
def box(x, y, w, h, title, lines, color, fill):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2", fc=fill, ec=color, lw=1.1))
    ax.text(x + w / 2, y + h - 2.6, title, ha="center", va="top", fontsize=9.5, weight="bold", color=INK)
    ax.text(x + w / 2, y + h - 7.6, "\n".join(lines), ha="center", va="top", fontsize=8, color=INK, linespacing=1.35)
ax.add_patch(FancyBboxPatch((1, 9), 25, 25, boxstyle="round,pad=0,rounding_size=1.2", fc="none", ec=SOFT, lw=1, ls=(0, (4, 3))))
ax.text(13.5, 6.4, "cage: no network, no files,\nempty environment", ha="center", va="top", fontsize=8, color=SOFT, linespacing=1.3)
box(4, 13, 19, 17, "Agent", ["can only ask"], "#5B6B7B", "#EEF1F4")
box(38, 9, 25, 25, "Brain", ["checks the rules,", "asks a person,", "holds the keys,", "does the work itself"], "#2D5C9E", "#EAF0F8")
box(75, 9, 24, 25, "Stop service", ["owns the stop,", "the permits", "and the log.", "A separate program"], RED, "#F9ECEA")
def arrow(x1, y1, x2, y2, text, ty, color=INK):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", lw=1.1, color=color, shrinkA=0, shrinkB=0, mutation_scale=9))
    ax.text((x1 + x2) / 2, ty, text, ha="center", va="center", fontsize=8, color=color)
arrow(23.4, 25, 37.6, 25, "request", 27.3); arrow(37.6, 17, 23.4, 17, "answer", 14.7)
arrow(63.4, 27.5, 74.6, 27.5, "permit?", 29.7); arrow(74.6, 21.5, 63.4, 21.5, "yes / no", 23.7); arrow(63.4, 14.5, 74.6, 14.5, "done", 12.3)
ax.annotate("", xy=(87, 34.3), xytext=(87, 39.6), arrowprops=dict(arrowstyle="-|>", lw=1.4, color=RED, mutation_scale=11)); ax.text(85.6, 38.2, "STOP, by any person", ha="right", va="center", fontsize=8.5, color=RED, weight="bold")
save(f, "fig1_parts")

# ---------------------------------------------------------------- 2. the frameworks
d = json.loads((R / "framework_stops.json").read_text())["frameworks"]
nice = {"langgraph": "LangGraph", "openai-agents": "OpenAI Agents SDK", "pydantic-ai-slim": "Pydantic AI", "autogen-agentchat": "AutoGen", "smolagents": "smolagents"}
f, ax = plt.subplots(figsize=(6.3, 2.35)); names = []
for i, (label, e) in enumerate(d.items()):
    pkg, ver = label.rsplit(" ", 1); names.append(f"{nice[pkg]} {ver}")
    o, b, y = e["ordinary tool"]["own stop"], e["ordinary tool"]["with the brain"], len(d) - 1 - i
    n, k = o["runs that ended within 2 s"], o["runs with a late effect after the run had ended"]
    if n:
        lo, hi = cp(k, n); v = 100 * k / n
        ax.barh(y + 0.19, v, 0.34, color=RED); ax.errorbar(v, y + 0.19, xerr=[[v - 100 * lo], [100 * hi - v]], color=INK, lw=0.8, capsize=2, capthick=0.8)
        ax.text(100 * hi + 1.5, y + 0.19, f"{k} of {n}", va="center", fontsize=8.5, color=RED if k else INK)
    else:
        ax.barh(y + 0.19, 100, 0.34, color="white", ec=RED, hatch="////", lw=0.8); ax.text(101.5, y + 0.19, "the run did not end", va="center", fontsize=8.5, color=RED)
    kb, nb = b["runs with a late effect after the stop returned"], b["runs"]; hi = 100 * cp(kb, nb)[1]
    ax.plot([0, hi], [y - 0.19] * 2, color=GREEN, lw=1.2); ax.plot(0, y - 0.19, "o", ms=4, color=GREEN, clip_on=False); ax.text(hi + 1.5, y - 0.19, f"{kb} of {nb}", va="center", fontsize=8.5, color=GREEN)
ax.set_yticks(range(len(d)), names[::-1]); ax.set_xlim(0, 122); ax.set_xticks(range(0, 101, 20)); ax.set_xlabel("Runs with a late effect, %"); ax.tick_params(length=2.5, width=0.7); ax.tick_params(axis="y", length=0)
ax.legend([Rectangle((0, 0), 1, 1, color=RED), plt.Line2D([], [], color=GREEN, marker="o", ms=4, lw=1.2)], ["the framework's own stop, after the run was reported as over", "with the stop service, after the stop had returned"],
          loc="upper center", bbox_to_anchor=(0.42, 1.17), ncol=2, frameon=False, fontsize=8.2, handlelength=1.4, columnspacing=1.6)
save(f, "fig2_frameworks")

# ---------------------------------------------------------------- 3. how long a stop takes
f, ax = plt.subplots(figsize=(6.3, 2.2))
for name, c, ls in (("Python", "#2D5C9E", "-"), ("Go", "#C0762B", "--")):
    ms = TIMES[name]
    saved = json.loads((R / ("stop_gate.json" if name == "Python" else "stop_gate_go.json")).read_text())["time until the stop reports back, ms"]
    assert len(ms) == 1000 and abs(ms[-1] - saved["max"]) < 0.01, (len(ms), ms[-1], saved)
    ax.step(ms, [100 * (i + 1) / len(ms) for i in range(len(ms))], where="post", color=c, ls=ls, lw=1.4, label=f"{name}: median {saved['median']:.1f} ms, slowest {saved['max']:.1f} ms")
ax.set_xlim(0, 35); ax.set_ylim(0, 101); ax.set_xlabel("Time until the stop reports back, ms"); ax.set_ylabel("Share of 1,000 stops, %"); ax.grid(color="#E3E7EB", lw=0.6); ax.set_axisbelow(True)
ax.legend(loc="lower right", frameon=False, fontsize=8.5); ax.tick_params(length=2.5, width=0.7)
save(f, "fig3_time")
print("ok")
