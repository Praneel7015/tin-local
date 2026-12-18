"""Validated public per-site configuration."""

import tomllib
from pathlib import Path

from pydantic import BaseModel, HttpUrl


class Site(BaseModel):
    name: str
    url: HttpUrl
    gsc_property: str | None = None
    bing_site: HttpUrl | None = None
    aliases: list[HttpUrl] = []
    brand_names: list[str] = []
    localities: list[str] = []
    languages: list[str] = ["en"]
    services: list[str] = []
    indexnow_key: str | None = None
    nap: dict[str, object] = {}
    citation_urls: list[HttpUrl] = []


def load_site(name: str, root: Path | None = None) -> Site:
    base = root or Path.cwd()
    data = tomllib.loads((base / "sites" / f"{name}.toml").read_text())
    local = base / "sites" / f"{name}.local.toml"
    if local.exists():
        override = tomllib.loads(local.read_text())
        base_nap = data.get("nap", {})
        data.update(override)
        if "nap" in override:
            data["nap"] = {**base_nap, **override["nap"]}
    return Site.model_validate(data)
