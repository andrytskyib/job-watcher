import pytest

from app.scrapers.djinni import DjinniScraper
from tests.scrapers.golden import assert_matches_golden


@pytest.mark.xfail(raises=NotImplementedError, reason="Djinni parser not implemented yet")
def test_parses_listing_fixture():
    assert_matches_golden(DjinniScraper, "djinni/page.html", {"primary_keyword": "JavaScript"})
