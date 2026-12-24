"""The figures of the paper and the report. Every number is read from bench/results; stop_times.json holds the milliseconds of
each of the 1,000 stops with each version of the stop service."""
import json
import sys
from math import comb
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[2] / "bench" / "results"
RED, GREEN, BLUE, ORANGE, INK, SOFT = "#B3392F", "#1F6F54", "#2D5C9E", "#C0762B", "#1B2430", "#6A7683"
NAMES = {"langgraph": "LangGraph", "openai-agents": "OpenAI Agents SDK", "pydantic-ai-slim": "Pydantic AI", "autogen-agentchat": "AutoGen", "smolagents": "smolagents"}
plt.rcParams.update({"font.family": ["Carlito", "Calibri", "DejaVu Sans"], "font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.7,
                     "svg.fonttype": "none", "pdf.fonttype": 42})


def save(f, name: str) -> None:
    for kind in ("png", "svg", "pdf"):
        f.savefig(HERE / "fig" / f"{name}.{kind}", dpi=600, bbox_inches="tight", pad_inches=0.03)
    plt.close(f)


def exact(k: int, n: int, a: float = 0.05) -> tuple[float, float]:
    """Exact two-sided 95 % interval (Clopper and Pearson), in percent."""
    def at_most(j: int, p: float) -> float:
        return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(j + 1))

    def edge(below) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(60):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if below(m) else (lo, m)
        return 100 * lo
    return (0.0 if k == 0 else edge(lambda p: 1 - at_most(k - 1, p) < a / 2)), (100.0 if k == n else edge(lambda p: at_most(k, p) > a / 2))


def parts() -> None:
    f, ax = plt.subplots(figsize=(6.3, 2.55))
    ax.set(xlim=(0, 100), ylim=(0, 40))
    ax.axis("off")

    def box(x, y, w, h, title, lines, color, fill):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2", fc=fill, ec=color, lw=1.1))
        ax.text(x + w / 2, y + h - 2.6, title, ha="center", va="top", fontsize=9.5, weight="bold", color=INK)
        ax.text(x + w / 2, y + h - 7.6, "\n".join(lines), ha="center", va="top", fontsize=8, color=INK, linespacing=1.35)

    def arrow(x1, x2, y, text, side):
        ax.annotate("", xy=(x2, y), xytext=(x1, y), arrowprops={"arrowstyle": "-|>", "lw": 1.1, "color": INK, "shrinkA": 0, "shrinkB": 0, "mutation_scale": 9})
        ax.text((x1 + x2) / 2, y + side, text, ha="center", va="center", fontsize=8, color=INK)
    ax.add_patch(FancyBboxPatch((1, 9), 25, 25, boxstyle="round,pad=0,rounding_size=1.2", fc="none", ec=SOFT, lw=1, ls=(0, (4, 3))))
    ax.text(13.5, 6.4, "cage: no network, no files,\nempty environment", ha="center", va="top", fontsize=8, color=SOFT, linespacing=1.3)
    box(4, 13, 19, 17, "Agent", ["can only ask"], "#5B6B7B", "#EEF1F4")
    box(38, 9, 25, 25, "Brain", ["checks the rules,", "asks a person,", "holds the keys,", "does the work itself"], BLUE, "#EAF0F8")
    box(75, 9, 24, 25, "Stop service", ["owns the stop,", "the permits", "and the log.", "A separate program"], RED, "#F9ECEA")
    arrow(23.4, 37.6, 25, "request", 2.3)
    arrow(37.6, 23.4, 17, "answer", -2.3)
    arrow(63.4, 74.6, 27.5, "permit?", 2.2)
    arrow(74.6, 63.4, 21.5, "yes / no", 2.2)
    arrow(63.4, 74.6, 14.5, "done", -2.2)
    ax.annotate("", xy=(87, 34.3), xytext=(87, 39.6), arrowprops={"arrowstyle": "-|>", "lw": 1.4, "color": RED, "mutation_scale": 11})
    ax.text(85.6, 38.2, "STOP, by any person", ha="right", va="center", fontsize=8.5, color=RED, weight="bold")
    save(f, "fig1_parts")


def frameworks() -> None:
    data = json.loads((RESULTS / "framework_stops.json").read_text("utf-8"))["frameworks"]
    f, ax = plt.subplots(figsize=(6.3, 2.35))
    names = []
    for i, (label, e) in enumerate(data.items()):
        package, version = label.rsplit(" ", 1)
        names.append(f"{NAMES[package]} {version}")
        own, brain, y = e["ordinary tool"]["own stop"], e["ordinary tool"]["with the brain"], len(data) - 1 - i
        n, k = own["runs that ended within 2 s"], own["runs with a late effect after the run had ended"]
        if 2 * n > own["runs"]:
            (lo, hi), v = exact(k, n), 100 * k / n
            ax.barh(y + 0.19, v, 0.34, color=RED)
            ax.errorbar(v, y + 0.19, xerr=[[v - lo], [hi - v]], color=INK, lw=0.8, capsize=2, capthick=0.8)
            ax.text(hi + 1.5, y + 0.19, f"{k} of {n}", va="center", fontsize=8.5, color=RED if k else INK)
        else:
            ax.barh(y + 0.19, 100, 0.34, color="white", ec=RED, hatch="////", lw=0.8)
            ax.text(101.5, y + 0.19, f"{own['runs'] - n} of {own['runs']}\ndid not end", va="center", fontsize=8.5, color=RED, linespacing=0.9)
        kb, nb = brain["runs with a late effect after the stop returned"], brain["runs"]
        hi = exact(kb, nb)[1]
        ax.plot([0, hi], [y - 0.19] * 2, color=GREEN, lw=1.2)
        ax.plot(0, y - 0.19, "o", ms=4, color=GREEN, clip_on=False)
        ax.text(hi + 1.5, y - 0.19, f"{kb} of {nb}", va="center", fontsize=8.5, color=GREEN)
    ax.set_yticks(range(len(data)), names[::-1])
    ax.set(xlim=(0, 122), xticks=range(0, 101, 20), xlabel="Runs with a late effect, %")
    ax.tick_params(length=2.5, width=0.7)
    ax.tick_params(axis="y", length=0)
    marks = [Rectangle((0, 0), 1, 1, color=RED), plt.Line2D([], [], color=GREEN, marker="o", ms=4, lw=1.2)]
    ax.legend(marks, ["the framework's own stop, after the run was reported as over", "with the stop service, after the stop had returned"], loc="upper center", bbox_to_anchor=(0.42, 1.17),
              ncol=2, frameon=False, fontsize=8.2, handlelength=1.4, columnspacing=1.6)
    save(f, "fig2_frameworks")


def times() -> None:
    f, ax = plt.subplots(figsize=(6.3, 2.2))
    for name, file, color, dash in (("Python", "stop_gate", BLUE, "-"), ("Go", "stop_gate_go", ORANGE, "--")):
        ms = json.loads((HERE / "stop_times.json").read_text("utf-8"))[name]
        saved = json.loads((RESULTS / f"{file}.json").read_text("utf-8"))["time until the stop reports back, ms"]
        assert len(ms) == saved["n"] and abs(ms[-1] - saved["max"]) < 0.01, "stop_times.json belongs to another measurement"
        ax.step(ms, [100 * (i + 1) / len(ms) for i in range(len(ms))], where="post", color=color, ls=dash, lw=1.4, label=f"{name}: median {saved['median']:.1f} ms, slowest {saved['max']:.1f} ms")
    ax.set(xlim=(0, 72), ylim=(0, 101), xlabel="Time until the stop reports back, ms", ylabel="Share of 1,000 stops, %")
    ax.grid(color="#E3E7EB", lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=False, fontsize=8.5)
    ax.tick_params(length=2.5, width=0.7)
    save(f, "fig3_time")


if __name__ == "__main__":
    (HERE / "fig").mkdir(exist_ok=True)
    parts()
    frameworks()
    times()
    sys.exit(0)
