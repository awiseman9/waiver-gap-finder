"""Draw the README charts into figures/. Run from the project root after score.py:
    .venv/bin/python src/charts.py
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from load import ROOT, is_dla_container, psc_code  # noqa: E402

FIG = ROOT / "figures"
TEXT, TEXT2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"  # categorical slots 1-3
MARKET_COLORS = {"Military logistics": BLUE, "Grant-funded building projects": ORANGE, "Other federal purchasing": AQUA}
LABEL_NAMES = {"brand_lock_in": "Brand / OEM lock-in", "not_made_here": "Not made in the U.S.",
               "unclear": "Unclear", "too_expensive": "Too expensive in the U.S."}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "text.color": TEXT, "axes.labelcolor": TEXT2,
    "xtick.color": TEXT2, "ytick.color": TEXT, "axes.edgecolor": GRID, "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE, "savefig.dpi": 200, "savefig.bbox": "tight",
})


def style(ax, grid_axis="x"):
    for s in ["top", "right", "left"]:
        ax.spines[s].set_visible(False)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def title(fig, ax, main, sub):
    ax.set_title(main, loc="left", fontsize=13, fontweight="bold", pad=24)
    ax.text(0, 1.02, sub, transform=ax.transAxes, color=TEXT2, fontsize=9.5)


def load():
    items = pd.read_csv(ROOT / "data" / "waiver_items_clean.csv")
    reasons = pd.read_csv(ROOT / "data" / "waiver_reasons.csv")
    scores = pd.read_csv(ROOT / "data" / "category_scores.csv", dtype={"psc_code": str})
    x = items.merge(reasons[["wid", "reason_label"]], on="wid")
    x["psc_code"] = x.psc.fillna("").map(psc_code)
    dla = [is_dla_container(c, t) for c, t in zip(x.psc_code, x.title)]
    x.loc[dla, "psc_code"] = "8150"
    return x, reasons, scores


def fig_reasons(reasons):
    order = ["brand_lock_in", "not_made_here", "unclear", "too_expensive"]
    c = reasons.reason_label.value_counts().reindex(order)
    fig, ax = plt.subplots(figsize=(8, 3))
    y = range(len(order))[::-1]
    ax.barh(list(y), c.values, height=0.55, color=BLUE)
    ax.set_yticks(list(y), [LABEL_NAMES[k] for k in order])
    for yi, v in zip(y, c.values):
        ax.text(v + 15, yi, f"{v:,}  ({v / c.sum():.0%})", va="center", color=TEXT, fontsize=9.5)
    ax.set_xlim(0, c.max() * 1.25)
    ax.set_xlabel("Waivers")
    style(ax)
    title(fig, ax, "Why agencies couldn't buy American",
          f"Reason for each of {c.sum():,} Made in America waivers, Nov 2021 - Dec 2026, classified by Claude")
    fig.savefig(FIG / "reasons.png")
    plt.close(fig)


def market(row, grant_share):
    if row.defense >= 0.5:
        return "Military logistics"
    if grant_share.get(row.psc_code, 0) >= 0.5:
        return "Grant-funded building projects"
    return "Other federal purchasing"


def fig_top(x, scores, n=15):
    nm = x[x.reason_label == "not_made_here"].drop_duplicates(["wid", "psc_code"])
    grant_share = nm.groupby("psc_code").src.apply(lambda s: (s == "FFA").mean())
    top = scores.head(n).copy()
    top["market"] = [market(r, grant_share) for r in top.itertuples()]
    names = {"8150": "Freight containers (ISO, Tricon, Quadcon)", "5340": "Door hardware and locksets",
             "4820": "Nonpowered valves, backflow preventers", "6210": "Lighting fixtures, exit signs",
             "8415": "Special-purpose clothing / PPE", "5975": "Electrical boxes and connectors",
             "5670": "Prefab building components", "4140": "Fans and blowers",
             "5680": "Misc construction materials", "6350": "Fire alarm and security systems",
             "4510": "Plumbing fixtures and faucets", "4130": "HVAC components and controls",
             "6110": "Electrical panels, load centers", "6625": "Electric meters and test instruments",
             "6530": "Hospital and accessibility furniture"}
    top["name"] = [names.get(c, cat) for c, cat in zip(top.psc_code, top.category)]

    fig, ax = plt.subplots(figsize=(9, 6.2))
    y = list(range(len(top)))[::-1]
    ax.barh(y, top.score, height=0.62, color=[MARKET_COLORS[m] for m in top.market],
            edgecolor=SURFACE, linewidth=1)
    ax.set_yticks(y, top.name)
    for yi, r in zip(y, top.itertuples()):
        ax.text(r.score + 0.006, yi, f"{r.score:.2f}   {r.waivers} waivers, {r.recency:.0%} since 2025",
                va="center", fontsize=8.5, color=TEXT2)
    ax.set_xlim(0, top.score.max() * 1.55)
    ax.set_xlabel("Opportunity score (0-1)")
    style(ax)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in MARKET_COLORS.values()]
    ax.legend(handles, MARKET_COLORS.keys(), loc="upper left", bbox_to_anchor=(0, -0.09), ncol=3,
              frameon=False, fontsize=9)
    title(fig, ax, "Top product gaps for a small Charleston manufacturer",
          "Product categories with no domestic source, scored on demand, recency, defense use, simplicity and capital")
    fig.savefig(FIG / "top_categories.png")
    plt.close(fig)


def fig_markets(x, scores):
    nm = x[x.reason_label == "not_made_here"].drop_duplicates(["wid", "psc_code"]).copy()
    nm["half"] = pd.to_datetime(nm.created).dt.to_period("Q").dt.asfreq("Q").map(
        lambda p: f"{p.year} H{1 if p.quarter <= 2 else 2}")
    building = ["5340", "4820", "6210", "5975", "5670", "4140", "5680", "6350", "4510", "6110"]
    series = {"Freight containers (DLA)": nm[nm.psc_code == "8150"],
              "Building products for grant projects": nm[nm.psc_code.isin(building) & (nm.src == "FFA")]}
    halves = [f"{y} H{h}" for y in range(2022, 2027) for h in (1, 2)]
    fig, ax = plt.subplots(figsize=(9, 4))
    for (name, d), color in zip(series.items(), [BLUE, ORANGE]):
        c = d.groupby("half").wid.nunique().reindex(halves, fill_value=0)
        ax.plot(range(len(halves)), c.values, color=color, linewidth=2, marker="o", markersize=6,
                markeredgecolor=SURFACE, markeredgewidth=1.5, label=name)
        i = int(c.values.argmax())
        right = i == len(halves) - 1
        ax.annotate(name, (i, c.values[i]), xytext=(-10 if right else 0, 0 if right else 9),
                    textcoords="offset points", ha="right" if right else "center",
                    va="center" if right else "bottom", fontsize=9, color=TEXT)
    ax.set_xticks(range(len(halves)), [h.replace(" ", "\n") for h in halves], fontsize=8.5)
    ax.set_ylabel("Waivers (no domestic source)")
    ax.set_ylim(0, None)
    ax.margins(y=0.2)
    style(ax, "y")
    ax.spines["left"].set_visible(False)
    ax.legend(frameon=False, loc="upper left", fontsize=9)
    title(fig, ax, "Two markets: military containers faded, building products took off",
          "Waivers per half-year where agencies found no U.S. maker (2026 H2 runs to Dec 8). Building products = top-ranked grant categories")
    fig.savefig(FIG / "two_markets.png")
    plt.close(fig)


def main():
    FIG.mkdir(exist_ok=True)
    x, reasons, scores = load()
    fig_reasons(reasons)
    fig_top(x, scores)
    fig_markets(x, scores)
    print("wrote", ", ".join(p.name for p in sorted(FIG.glob("*.png"))))


if __name__ == "__main__":
    main()
