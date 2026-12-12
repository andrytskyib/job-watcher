import pytest

from app.scrapers.dou import DouScraper
from tests.scrapers.golden import assert_matches_golden


@pytest.mark.xfail(raises=NotImplementedError, reason="DOU parser not implemented yet")
def test_parses_rss_fixture():
    assert_matches_golden(DouScraper, "dou/feed.xml", {"category": "Front End"})
