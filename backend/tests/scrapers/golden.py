"""Shared golden-file check: parse a fixture, compare with expected.json field by field."""

import json
from pathlib import Path
from typing import Any

from app.scrapers.base import BaseScraper, VacancyDTO

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class _NoFetch:
    async def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        raise AssertionError("parse tests must not fetch")


def assert_matches_golden(scraper_cls: type[BaseScraper], fixture: str, params: dict[str, Any]):
    raw = (FIXTURES / fixture).read_text(encoding="utf-8")
    expected = json.loads((FIXTURES / fixture).with_name("expected.json").read_text("utf-8"))
    got = scraper_cls(_NoFetch()).parse(raw, params)

    assert all(isinstance(v, VacancyDTO) for v in got)
    assert [v.external_id for v in got] == [e["external_id"] for e in expected]
    for v, e in zip(got, expected, strict=True):
        prefix = e.pop("description_prefix")
        assert v.model_dump(mode="json", exclude={"description"}) == e, v.external_id
        # Whitespace-insensitive: line breaks between HTML blocks are layout, not content.
        assert " ".join(v.description.split()).startswith(" ".join(prefix.split())), v.external_id
        assert "<" not in v.description, f"{v.external_id}: description must be plain text"
