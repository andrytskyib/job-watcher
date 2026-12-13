"""Loads config/sources.yaml: the declarative list of sources."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.config import settings

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "sources.yaml"


class RateLimit(BaseModel):
    min_delay_seconds: float = 2.0
    max_concurrency: int = 1


class SourceConfig(BaseModel):
    name: str
    enabled: bool = True
    scraper: str  # BaseScraper subclass name
    base_url: str
    params: dict[str, Any] = {}  # source-side filtering: broad category ONLY
    interval_minutes: int | None = Field(None, ge=1)  # None = defaults.interval_minutes
    rate_limit: RateLimit | None = None  # None = defaults.rate_limit
    fixture: str | None = None  # path under backend/tests/fixtures/


class Defaults(BaseModel):
    interval_minutes: int = Field(60, ge=1)
    jitter_minutes: int = Field(5, ge=0)
    user_agent: str
    rate_limit: RateLimit = RateLimit()


class SourcesFile(BaseModel):
    defaults: Defaults
    sources: list[SourceConfig]


def load_sources(path: Path | None = None) -> SourcesFile:
    path = path or settings.sources_file or CONFIG_PATH
    return SourcesFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
