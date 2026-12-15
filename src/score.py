"""Score product categories as opportunities for a small Charleston, SC manufacturer.

Uses only waivers that src/classify.py labeled not_made_here (the government looked
for a U.S. maker and found none). Groups waived items by 4-character PSC code and scores:

  demand      (from data)  number of waivers, log-scaled to 0-1
  recency     (from data)  share of waivers filed 2025 or later
  defense     (from data)  share of waivers from the Department of Defense
  simplicity  (judgment)   1-5, from data/psc_judgments.csv: can a small shop make it?
  capital     (judgment)   1-5, from data/psc_judgments.csv: 5 = little capital needed

score = 0.30 demand + 0.15 recency + 0.15 defense + 0.20 simplicity + 0.20 capital
(the judgment columns are rescaled 1-5 -> 0-1). Edit WEIGHTS or the judgments CSV and rerun.

Writes data/category_scores.csv. Run from the project root:
    .venv/bin/python src/score.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from load import ROOT, is_dla_container, psc_code  # noqa: E402

ITEMS = ROOT / "data" / "waiver_items_clean.csv"
REASONS = ROOT / "data" / "waiver_reasons.csv"
JUDGMENTS = ROOT / "data" / "psc_judgments.csv"
OUT = ROOT / "data" / "category_scores.csv"

MIN_WAIVERS = 3
WEIGHTS = dict(demand=0.30, recency=0.15, defense=0.15, simplicity=0.20, capital=0.20)


def main() -> None:
    items = pd.read_csv(ITEMS)
    reasons = pd.read_csv(REASONS)[["wid", "reason_label", "reason_stated"]]
    x = items.merge(reasons, on="wid", how="inner")
    x = x[x.reason_label == "not_made_here"].copy()

    x["psc_code"] = x.psc.fillna("").map(psc_code)
    dla = [is_dla_container(c, t) for c, t in zip(x.psc_code, x.title)]
    x.loc[dla, ["psc_code", "psc"]] = ["8150", "8150 - FREIGHT CONTAINERS"]
    x = x[x.psc_code != ""]
    x["year"] = x.created.str[:4].astype(int)

    # One row per (waiver, PSC) so a waiver listing several items in one PSC counts once.
    w = x.drop_duplicates(["wid", "psc_code"])
    g = w.groupby("psc_code").agg(
        category=("psc", lambda s: s.mode().iat[0].split(" - ", 1)[-1].title()),
        waivers=("wid", "size"),
        agencies=("agency", "nunique"),
        first=("created", "min"),
        last=("created", "max"),
        recency=("year", lambda s: (s >= 2025).mean()),
        defense=("agency", lambda s: (s == "Department of Defense").mean()),
        stated_share=("reason_stated", "mean"),
    )
    g["items"] = x.groupby("psc_code").size()
    g["examples"] = x.groupby("psc_code")["product"].agg(
        lambda s: " | ".join(s.dropna().astype(str).str.strip().str[:40].drop_duplicates().head(4)))
    g["top_agency"] = w.groupby("psc_code")["agency"].agg(lambda s: s.mode().iat[0])
    g = g[g.waivers >= MIN_WAIVERS]

    j = pd.read_csv(JUDGMENTS, dtype={"psc_code": str}).set_index("psc_code")
    missing = sorted(set(g.index) - set(j.index))
    if missing:
        print(f"warning: no judgment for {missing}; they are left unscored")
    g = g.join(j, how="left")

    g["demand"] = np.log1p(g.waivers) / np.log1p(g.waivers.max())
    s = (g.simplicity - 1) / 4
    c = (g.capital_light - 1) / 4
    g["score"] = (WEIGHTS["demand"] * g.demand + WEIGHTS["recency"] * g.recency + WEIGHTS["defense"] * g.defense
                  + WEIGHTS["simplicity"] * s + WEIGHTS["capital"] * c).round(3)
    g = g.sort_values("score", ascending=False)
    g.insert(0, "rank", range(1, len(g) + 1))
    for col in ["recency", "defense", "stated_share", "demand"]:
        g[col] = g[col].round(2)
    g.reset_index().to_csv(OUT, index=False)

    print(f"{w.wid.nunique():,} not-made-here waivers -> {len(g)} categories with >= {MIN_WAIVERS} waivers; wrote {OUT}")
    cols = ["rank", "category", "waivers", "recency", "defense", "simplicity", "capital_light", "score"]
    with pd.option_context("display.width", 200, "display.max_colwidth", 45):
        print(g.reset_index()[["psc_code"] + cols].head(20).to_string(index=False))


if __name__ == "__main__":
    main()
