# Adapted from tin-computer/tin workflow_packages/organic.content_efficacy/main.py @3313c10 (Apache-2.0). Modified: CSV export comparisons without hosted analytics.
import csv
from pathlib import Path


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def analyze(directory):
    base = Path(directory)
    rows = []
    for f in base.glob("*.csv"):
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
            ctr = float(r.get("CTR", 0))
        except ValueError:
            continue
        norm.append({**r, "clicks": clicks, "impressions": impr, "position": pos, "ctr": ctr})
    return {
        "striking_distance": [r for r in norm if 5 <= r["position"] <= 20 and r["impressions"] > 0],
        "low_ctr": [r for r in norm if r["impressions"] >= 100 and r["ctr"] < 0.02],
        "rows": norm,
    }
