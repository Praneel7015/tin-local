# Adapted from tin-computer/tin workflow_packages/organic.content_efficacy/main.py @3313c10 (Apache-2.0). Modified: CSV export comparisons without hosted analytics.
import csv
from pathlib import Path


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def keyrow(r):
    return r.get("Page") or r.get("Top pages") or r.get("Top queries") or r.get("Query") or ""


def to_ratio(value):
    """CTR as a ratio; Search Console exports it as '1.23%' or 0.0123."""
    text = str(value or 0).strip()
    return float(text[:-1]) / 100 if text.endswith("%") else float(text)


def analyze(directory):
    base = Path(directory)
    rows = []
    # Oldest export first, so later rows are the more recent observations.
    for f in sorted(base.glob("*.csv"), key=lambda p: p.stat().st_mtime):
        try:
            rows += read_csv(f)
        except OSError:
            pass
    norm = []
    for r in rows:
        try:
            clicks = float(r.get("Clicks", 0))
            impr = float(r.get("Impressions", 0))
            pos = float(r.get("Position", 0))
            ctr = to_ratio(r.get("CTR", 0))
        except ValueError:
            continue
        norm.append({**r, "clicks": clicks, "impressions": impr, "position": pos, "ctr": ctr})
    # Keep only the latest observation per page or query before filtering, so an
    # older export cannot keep a finding alive after the newer one improves.
    latest = {}
    for i, r in enumerate(norm):
        latest[keyrow(r) or f"__row{i}"] = r
    norm = list(latest.values())
    files = sorted(base.glob("*.csv"), key=lambda p: p.stat().st_mtime)
    previous = []
    if len(files) >= 2:
        try:
            previous = read_csv(files[-2])
        except OSError:
            pass
    latest_rows = read_csv(files[-1]) if files else rows
    old = {keyrow(r): r for r in previous if keyrow(r)}
    current = {keyrow(r): r for r in latest_rows if keyrow(r)}
    comparisons = []
    for k, row in current.items():
        try:
            oldrow = old.get(k, {})
            comparisons.append({"key":k,"clicks_delta":float(row.get("Clicks",0))-float(oldrow.get("Clicks",0)),"impressions_delta":float(row.get("Impressions",0))-float(oldrow.get("Impressions",0))})
        except ValueError:
            continue
    new_queries = [k for k in current if k not in old]
    lost_queries = [k for k in old if k not in current]
    return {
        "striking_distance": [r for r in norm if 5 <= r["position"] <= 20 and r["impressions"] > 0],
        "low_ctr": [r for r in norm if r["impressions"] >= 100 and r["ctr"] < 0.02],
        "rows": norm,
        "comparison": comparisons,
        "new_queries": new_queries,
        "lost_queries": lost_queries,
        "pages_losing_clicks": [x for x in comparisons if x["clicks_delta"] < 0],
    }
