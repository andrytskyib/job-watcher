"""Shared by tests/test_pipeline.py and tests/e2e/test_pipeline.py: run the pipeline on fixtures,
with sources that fail or pages edited on the fly."""

import asyncio
import re
from pathlib import Path
from typing import Any

from app import fetchers
from app.pipeline import run_once
from app.sources_config import SourcesFile, load_sources

DOU_ITEM = "382544"  # Preply, "Senior II Full-Stack Engineer (Front-end Heavy)"


class FixtureFetcher(fetchers.FixtureFetcher):
    """`broken` sources fail; `edit` rewrites a source's page (drop an item, change an id)."""

    def __init__(self, cfg: SourcesFile, broken: set[str] = frozenset(), edit=None) -> None:  # type: ignore[assignment]
        super().__init__(cfg)
        self.names = {fetchers.cache_key(s.base_url, s.params): s.name for s in cfg.sources}
        self.broken, self.edit = broken, edit or {}

    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        name = self.names[fetchers.cache_key(url, params)]
        if name in self.broken:
            raise RuntimeError("layout changed")
        text = await super().get_text(url, params)
        return self.edit[name](text) if name in self.edit else text


def drop_item(ext_id: str):
    return lambda xml: re.sub(rf"<item>(?:(?!</item>).)*?/{ext_id}/.*?</item>", "", xml, flags=re.S)


def run(db, cfg: SourcesFile | None = None, **kw):
    cfg = cfg or load_sources()
    return asyncio.run(run_once(db, cfg, FixtureFetcher(cfg, **kw)))


def copy_item(xml: str, new_id: str = "999999") -> str:
    item = re.search(rf"<item>(?:(?!</item>).)*?/{DOU_ITEM}/.*?</item>", xml, flags=re.S)
    assert item
    return item[0].replace(DOU_ITEM, new_id)


def open_feed() -> str:
    """The DOU fixture page, to build extra items from."""
    return (Path(__file__).parent / "fixtures" / "dou" / "feed.xml").read_text()
