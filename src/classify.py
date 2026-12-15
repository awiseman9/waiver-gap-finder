"""Classify each waiver's justification with Claude.

Labels (one per waiver):
  not_made_here    - no domestic source makes it, or none offered / responded
  too_expensive    - a domestic version exists but costs too much (or public-interest cost argument)
  brand_lock_in    - a specific brand, model, OEM part, patent or compatibility with existing equipment is required
  unclear          - the text gives too little to tell

Reads the raw CSVs (withdrawn and denied waivers dropped, as in load.py) and writes
data/waiver_reasons.csv, one row per waiver. Answers are cached in
data/cache/reasons.jsonl keyed on waiver id + text + prompt version, so reruns only
pay for new or changed waivers.

Usage (from the project root; needs `ant auth login` or ANTHROPIC_API_KEY):
    .venv/bin/python src/classify.py --dry-run          # show one prompt and a size estimate, no API calls
    .venv/bin/python src/classify.py --limit 25         # classify a sample
    .venv/bin/python src/classify.py                    # classify everything
    .venv/bin/python src/classify.py --raw data/raw/2026-12-15
"""
import argparse
import hashlib
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from load import DROP_STATUSES, RAW, ROOT, SOURCES  # noqa: E402

OUT = ROOT / "data" / "waiver_reasons.csv"
CACHE = ROOT / "data" / "cache" / "reasons.jsonl"
MODEL = "claude-opus-5-5"
PROMPT_VERSION = "v1"
LABELS = ["not_made_here", "too_expensive", "brand_lock_in", "unclear"]

# Free-text fields per source file, in the order they are shown to the model.
TEXT_FIELDS = {
    "ffa-waivers.csv": {
        "Program": "Description_of_program(s),_project(s),_or_award(s)_applicable_to_waiver",
        "Project": "Infrastructure_project_description_and_location",
        "Items covered": "Description_of_items,_products_and_materials_or_categories_of_such_anticipated_to_be_covered_by_this_waiver.",
    },
    "procurement-waivers.csv": {
        "Summary": "Summary_of_Procurement_(500_word_max)",
        "Public interest reason": "Please_describe_why_this_is_in_the_public_interest_(500_word_max)",
        "Sources sought / RFI issued": "Was_a_Sources_Sought_or_Request_for_Information_issued?",
    },
    "urgent-report-waivers.csv": {
        "Summary": "Summary_of_procurement",
        "Did urgency contribute to nonavailability": "Identify_whether_urgency_may_have_contributed_to_the_nonavailability",
        "Explanation": "Please_explain",
    },
}

SYSTEM = """You classify U.S. federal "Made in America" waivers: cases where an agency was allowed to buy a non-domestic product. For each waiver, decide the main reason the agency could not buy a domestic product.

Labels:
- not_made_here: no U.S. manufacturer makes the item, or market research / sources-sought / solicitations found no domestic offers. Generic products (containers, door hardware, valves, HVAC units, building materials) that are simply unavailable domestically belong here.
- too_expensive: a domestic product exists but its cost is unreasonable, or the waiver argues cost, budget or schedule impact in the public interest.
- brand_lock_in: the agency needs one specific brand, model, OEM part, patented technology, or compatibility with equipment it already owns, and that brand is made abroad. A waiver that names a specific manufacturer's product as the requirement is brand_lock_in even if it does not use the words "brand name".
- unclear: the text does not give enough to tell.

Pick the single best label. If both a named brand and "no domestic source" appear, choose brand_lock_in when the requirement is for that specific brand or model, and not_made_here when the brand is just what was found after looking for any domestic source.

Set stated to true only if the waiver text explicitly states the reason; false if you are inferring it (for example from a brand name in the product description).

reason: one plain sentence, at most 25 words, citing what in the text led to the label."""

SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": LABELS},
        "stated": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["label", "stated", "reason"],
    "additionalProperties": False,
}


def clean(s) -> str:
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return ""
    return re.sub(r"\s+", " ", str(s)).strip()


def product_names(js) -> str:
    try:
        items = json.loads(js)
    except (TypeError, ValueError):
        return ""
    names = []
    for it in items:
        bits = [clean(it.get("product_name")), clean(it.get("psc")), clean(it.get("quantity") and f"qty {it.get('quantity')}")]
        names.append("; ".join(b for b in bits if b))
    return "\n".join(f"- {n}" for n in names if n)


def build_waivers(raw_dir: Path) -> pd.DataFrame:
    rows = []
    for name, src in SOURCES:
        df = pd.read_csv(raw_dir / name, low_memory=False)
        df = df[~df.Request_Status.astype(str).isin(DROP_STATUSES)]
        for _, r in df.iterrows():
            parts = [
                f"Title: {clean(r['Waiver_Title'])}",
                f"Agency: {clean(r['Agency_Name'])}",
                f"Waiver type: {clean(r.get('Waiver_Type', 'Urgent requirement'))}",
            ]
            items = product_names(r["Waived_Item(s)_JSON"])
            if items:
                parts.append("Waived items:\n" + items)
            for label, col in TEXT_FIELDS[name].items():
                v = clean(r.get(col))
                if v:
                    parts.append(f"{label}: {v}")
            text = "\n".join(parts)
            key = hashlib.sha256(f"{PROMPT_VERSION}|{r['_id']}|{text}".encode()).hexdigest()[:16]
            rows.append(dict(wid=r["_id"], src=src, agency=r["Agency_Name"], created=str(r["created"])[:10],
                             title=clean(r["Waiver_Title"]), text=text, key=key))
    return pd.DataFrame(rows)


def load_cache() -> dict:
    out = {}
    if CACHE.exists():
        for line in CACHE.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                out[d["key"]] = d
    return out


def classify_one(client, model: str, text: str) -> dict:
    kwargs = dict(
        model=model,
        max_tokens=2000,
        system=SYSTEM,
        messages=[{"role": "user", "content": text}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if model in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"):
        # Retry on another model if a safety classifier declines (rare for this data).
        resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
    else:
        resp = client.messages.create(**kwargs)
    if resp.stop_reason == "refusal":
        return dict(label="error", stated=False, reason="model declined", model=resp.model)
    if resp.stop_reason == "max_tokens":
        return dict(label="error", stated=False, reason="hit max_tokens", model=resp.model)
    txt = next(b.text for b in resp.content if b.type == "text")
    d = json.loads(txt)
    d["model"] = resp.model
    d["input_tokens"] = resp.usage.input_tokens
    d["output_tokens"] = resp.usage.output_tokens
    return d


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", type=Path, default=RAW, help="folder holding the three raw CSVs")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--limit", type=int, help="classify at most N uncached waivers (random sample, fixed seed)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true", help="print one prompt and a size estimate; no API calls")
    a = ap.parse_args()

    w = build_waivers(a.raw)
    cache = load_cache()
    todo = w[~w.key.isin(cache)]
    if a.limit:
        todo = todo.sample(min(a.limit, len(todo)), random_state=0)
    chars = todo.text.str.len().sum() + len(SYSTEM) * len(todo)
    print(f"{len(w):,} waivers; {len(w) - len(w[~w.key.isin(cache)]):,} cached; {len(todo):,} to classify "
          f"(~{chars / 4 / 1e6:.2f}M input tokens) with {a.model}")

    if a.dry_run:
        if len(todo):
            print("\n--- example prompt ---\n" + todo.iloc[0].text)
        return

    if len(todo):
        import anthropic
        client = anthropic.Anthropic()
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        lock = threading.Lock()
        errors = 0
        with open(CACHE, "a") as f, ThreadPoolExecutor(a.workers) as ex:
            futs = {ex.submit(classify_one, client, a.model, r.text): r for r in todo.itertuples()}
            for i, fut in enumerate(as_completed(futs), 1):
                r = futs[fut]
                try:
                    d = fut.result()
                except anthropic.AuthenticationError:
                    sys.exit("Not signed in: run `ant auth login` or set ANTHROPIC_API_KEY.")
                except anthropic.APIError as e:
                    errors += 1
                    print(f"  {r.wid}: {type(e).__name__}: {e}")
                    continue
                d.update(key=r.key, wid=r.wid, prompt_version=PROMPT_VERSION)
                with lock:
                    f.write(json.dumps(d) + "\n")
                    f.flush()
                    cache[r.key] = d
                if i % 100 == 0 or i == len(todo):
                    print(f"  {i:,}/{len(todo):,}")
        if errors:
            print(f"{errors} waivers failed; rerun to retry them.")

    res = pd.DataFrame([{**cache[k], "key": k} for k in w.key if k in cache])
    if res.empty:
        return
    out = w.drop(columns="text").merge(res[["key", "label", "stated", "reason", "model"]], on="key")
    out = out.drop(columns="key").rename(columns={"label": "reason_label", "stated": "reason_stated", "reason": "reason_note"})
    out.to_csv(OUT, index=False)
    print(f"wrote {OUT} ({len(out):,} of {len(w):,} waivers classified)")
    print(out.reason_label.value_counts().to_string())


if __name__ == "__main__":
    main()
