"""Validated public per-site configuration."""

import tomllib
from pathlib import Path

from pydantic import BaseModel, HttpUrl


class Site(BaseModel):
    name: str
    url: HttpUrl
    aliases: list[HttpUrl] = []
    brand_names: list[str] = []
    localities: list[str] = []
    languages: list[str] = ["en"]
    services: list[str] = []
    phone: str | None = None
    address: str | None = None


def load_site(name: str, root: Path | None = None) -> Site:
    path = (root or Path.cwd()) / "sites" / f"{name}.toml"
    return Site.model_validate(tomllib.loads(path.read_text()))
