# Waiver Gap Finder

**What does the U.S. government want to buy American but can't?**

Federal agencies must buy American-made products. When they can't, they file a public
"Made in America" waiver at [madeinamerica.gov/waivers](https://www.madeinamerica.gov/waivers/).
This project reads all 2,936 active and past waivers (Nov 2021 to Dec 2026), sorts out *why*
each one was needed, and ranks the product gaps as opportunities for a small manufacturer in
Charleston, SC.

## Findings

![Why agencies couldn't buy American](figures/reasons.png)

**1. Half the waivers aren't real gaps.** 48% are brand or OEM lock-in: an agency needs one
specific instrument, part or patented system (a Leica microscope, a Honeywell heat exchanger,
reagents for an analyzer it already owns). No new U.S. factory fixes those. Only 2% claim a U.S.
product exists but costs too much.

**2. 1,233 waivers (42%) are true "not made here" gaps.** The agency looked for a U.S. maker,
often through a solicitation or sources-sought notice, and found none. These are the
opportunities.

![Top product gaps](figures/top_categories.png)

**3. Two markets, moving in opposite directions.**

![Two markets](figures/two_markets.png)

- **Military logistics: shipping containers.** The Defense Logistics Agency (DLA) filed 55
  waivers for ISO, Tricon, Quadcon and Bicon containers, almost all saying "no domestic offers
  were received." It is the single biggest gap for a simple fabricated product, and it suits a
  steel shop near the Port of Charleston. But it peaked in 2022-23 and only 2 waivers have been
  filed since 2025. Either U.S. suppliers appeared or DLA stopped asking. Check current DLA
  solicitations on SAM.gov and DIBBS before treating it as a live market.
- **Grant-funded building projects: door hardware, valves, lighting, electrical boxes.** The Build
  America, Buy America Act (BABA) applies Buy American rules to federally funded construction,
  above all HUD housing projects. Waivers for ordinary building products went from zero before
  late 2024 to 43 in the second half of 2026. Door hardware and locksets (24 waivers, all since
  2025, many imported from China and Taiwan), backflow preventers, light fixtures and electrical
  boxes are simple enough for a small shop to make, and demand is rising.

**4. Navy shipboard hardware is mostly not an opening.** Military Sealift Command's sea valves,
fire main valves and watertight doors are mostly tied to specific OEMs (Crane Chempharma and
others): 9 of 17 items were brand lock-in.

## How the ranking works

Only "not made here" waivers count. Waived items are grouped by 4-character Product Service Code
(PSC), and each group with at least 3 waivers gets a score from 0 to 1:

| Factor | Weight | Source |
|---|---|---|
| Demand: number of waivers (log scale) | 30% | data |
| Recency: share filed in 2025 or later | 15% | data |
| Defense: share filed by the Department of Defense | 15% | data |
| Simplicity: can a small shop make it? (1-5) | 20% | judgment, `data/psc_judgments.csv` |
| Capital: how little equipment it needs (1-5) | 20% | judgment, `data/psc_judgments.csv` |

The two judgment columns are estimates, with a one-line rationale for each category. Edit them, or
the weights at the top of `src/score.py`, and rerun to fit a different shop.

## How each waiver was classified

Most waivers never state a reason. They describe the item, often by brand and model. So each
waiver's title, agency, waived items and free-text fields were given to Claude (Opus 5.5), which
labeled it `not_made_here`, `too_expensive`, `brand_lock_in` or `unclear`, wrote a one-sentence
explanation, and flagged whether the reason was **stated** in the text or **inferred**.

About 74% of labels are inferred. They are reliable enough for sorting and ranking, but don't quote
an inferred label as the agency's official reason. The 776 waivers with stated reasons can be
quoted directly. The full run cost about $17.50; answers are cached in `data/cache/reasons.jsonl`,
so reproducing the results costs nothing unless the prompt or the data change.

## Data

| File | Contents |
|---|---|
| `data/raw/` | The three CSVs from madeinamerica.gov as downloaded on Dec 15, 2026 (unchanged) |
| `data/waiver_items_clean.csv` | One row per waived item (3,396), withdrawn and denied waivers dropped |
| `data/waiver_reasons.csv` | One row per waiver (2,936) with `reason_label`, `reason_stated`, `reason_note` |
| `data/category_scores.csv` | Ranked product categories with all score components and example products |
| `data/psc_judgments.csv` | Hand-scored simplicity and capital for each category |

## Reproduce

```bash
/opt/homebrew/bin/python3.12 -m venv .venv      # Python 3.10 or newer
.venv/bin/pip install -r requirements.txt

.venv/bin/python src/load.py             # build data/waiver_items_clean.csv (add --download for fresh data)
.venv/bin/python src/classify.py         # label waivers with Claude; cached answers are reused
.venv/bin/python src/score.py            # rank categories
.venv/bin/python src/charts.py           # draw figures/
```

`classify.py` needs Anthropic API credentials (`ant auth login`, or `ANTHROPIC_API_KEY`) only for
waivers that aren't already in the cache. `--download` saves fresh CSVs into a new dated folder
under `data/raw/` and never overwrites earlier downloads.

## Caveats

- A waiver shows a gap existed at one moment, not a steady market. Quantities are often small, and
  most procurement waivers have expired. Treat the ranking as a lead list, then check live
  solicitations.
- PSC codes are entered by agencies and are sometimes vague. DLA filed 17 container waivers under
  the generic code "81"; those are folded into freight containers (8150).
- Grant waivers (BABA) often bundle a whole building's products into one waiver, so one waiver
  can mean many items.
