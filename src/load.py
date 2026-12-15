"""Load Made in America waiver CSVs and build data/waiver_items_clean.csv.

One output row per waived item (from the Waived_Item(s)_JSON field), with
withdrawn and denied waivers dropped and the first-pass focus categories tagged.

Usage (from the project root):
    .venv/bin/python src/load.py                 # use the CSVs in data/raw/
    .venv/bin/python src/load.py --download      # fetch fresh CSVs into data/raw/<today>/ and use them
    .venv/bin/python src/load.py --raw data/raw/2026-12-15

Raw files are never modified: a download goes into a new dated folder and
refuses to overwrite an existing one.
"""
import argparse
import datetime as dt
import json
import sys
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "waiver_items_clean.csv"

BASE_URL = "https://www.madeinamerica.gov/media/waivers/"
SOURCES = [  # (file name, short source label)
    ("ffa-waivers.csv", "FFA"),
    ("procurement-waivers.csv", "Procurement"),
    ("urgent-report-waivers.csv", "Urgent"),
]
DROP_STATUSES = {"Withdrawn", "Denied"}

# First-pass focus categories, keyed on the item's PSC code (and agency for Navy).
NAVY_PSC = {"20", "2040", "2090", "4810", "4820"}
FOCUS_READ = {
    "ISO shipping containers": "Not made here (no domestic offers)",
    "Door hardware": "Not made here (imports from China/Taiwan)",
    "Navy shipboard hardware": "Mostly brand/OEM lock-in",
}


def download(dest: Path) -> None:
    if dest.exists():
        sys.exit(f"{dest} already exists; not overwriting raw data.")
    tmp = dest.with_name(dest.name + ".partial")
    tmp.mkdir(parents=True, exist_ok=True)
    for name, _ in SOURCES:
        req = urllib.request.Request(BASE_URL + name, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        if not data.startswith(b"_id,"):
            sys.exit(f"{name}: unexpected content, not a waiver CSV")
        (tmp / name).write_bytes(data)
        print(f"downloaded {name} ({len(data):,} bytes)")
    tmp.rename(dest)  # only appears once all three files are in


def psc_code(psc: str) -> str:
    return psc.split(" - ")[0].strip()


def is_dla_container(code: str, title: str) -> bool:
    # DLA Troop Support filed 17 Tricon/Quadcon container waivers under the generic PSC "81",
    # titled with their SPE8ED solicitation number instead of the product.
    t = str(title).upper()
    return code == "81" and (t.startswith("SPE8ED") or "TRICON" in t)


def focus_category(psc: str, agency: str, title: str = ""):
    code = psc_code(psc)
    if code == "8150" or is_dla_container(code, title):
        return "ISO shipping containers"
    if code == "5340":
        return "Door hardware"
    if code in NAVY_PSC and agency == "Department of Defense":
        return "Navy shipboard hardware"
    return None


def load_items(raw_dir: Path) -> pd.DataFrame:
    rows = []
    for name, src in SOURCES:
        df = pd.read_csv(raw_dir / name, low_memory=False)
        for _, r in df.iterrows():
            if str(r.get("Request_Status")) in DROP_STATUSES:
                continue
            try:
                items = json.loads(r["Waived_Item(s)_JSON"])
            except (TypeError, ValueError):
                items = []
            for it in items:
                rows.append(dict(
                    src=src,
                    wid=r["_id"],
                    agency=r["Agency_Name"],
                    type=r.get("Waiver_Type", "Urgent"),  # urgent CSV has no Waiver_Type
                    status=r["Request_Status"],
                    created=str(r["created"])[:10],
                    naics=(it.get("naics") or "").strip(),
                    psc=(it.get("psc") or "").strip(),
                    product=(it.get("product_name") or "").strip(),
                    qty=it.get("quantity"),
                    title=r["Waiver_Title"],
                ))
    x = pd.DataFrame(rows)
    x["focus_category"] = [focus_category(p, a, t) for p, a, t in zip(x.psc, x.agency, x.title)]
    x["first_pass_read"] = x.focus_category.map(FOCUS_READ)
    return x


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--download", action="store_true", help="fetch fresh CSVs into data/raw/<today>/")
    ap.add_argument("--raw", type=Path, help="folder holding the three raw CSVs (default: data/raw/)")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()

    raw_dir = a.raw or RAW
    if a.download:
        raw_dir = RAW / dt.date.today().isoformat()
        download(raw_dir)

    x = load_items(raw_dir)
    x.to_csv(a.out, index=False)
    print(f"read {raw_dir}; wrote {a.out} ({len(x):,} items)")
    print(x.src.value_counts().to_string())
    print("created:", x.created.min(), "to", x.created.max())
    print(x.focus_category.value_counts().to_string())


if __name__ == "__main__":
    main()
