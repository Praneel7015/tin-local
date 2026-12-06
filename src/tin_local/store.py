"""Plain JSON run history."""

import json
from datetime import UTC, datetime
from pathlib import Path


def save(site: str, workflow: str, result: dict, root: Path | None = None) -> Path:
    base = (root or Path.cwd()) / "data" / site / workflow
    base.mkdir(parents=True, exist_ok=True)
    result = {
        **result,
        "site": site,
        "workflow": workflow,
        "timestamp": datetime.now(UTC).isoformat(),
    }
    path = base / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ".json")
    payload = json.dumps(result, indent=2, ensure_ascii=False)
    path.write_text(payload)
    (base / "latest.json").write_text(payload)
    return path


def latest(site: str, workflow: str) -> dict | None:
    p = Path("data") / site / workflow / "latest.json"
    return json.loads(p.read_text()) if p.exists() else None
