"""Fetch ONE fresh sample for a source, sanitize it, save it as its test fixture.

    uv run python -m scripts.refresh_fixtures dou-frontend
    uv run python -m scripts.refresh_fixtures dou-frontend --from-file raw.xml   # no network

Then re-run the parser tests and review the diff of expected.json by hand (never auto-accept).
"""

import argparse
import re
import sys
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser

from app.sources_config import load_sources

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
RSS_MAX_ITEMS = 12
_DROP_TAGS = "style, svg, noscript, iframe, link, meta, input[type=hidden]"


def sanitize_html(html: str) -> str:
    tree = LexborHTMLParser(html)
    for node in tree.css("script"):
        if node.attributes.get("type") != "application/ld+json":
            node.decompose()
    for node in tree.css(_DROP_TAGS):
        node.decompose()
    out = tree.html or ""
    out = re.sub(r"<!--.*?-->", "", out, flags=re.S)
    out = re.sub(r'\s(nonce|data-csrf[\w-]*)="[^"]*"', "", out)
    return re.sub(r"\n\s*\n+", "\n", out)


def sanitize_rss(xml: str, max_items: int = RSS_MAX_ITEMS) -> str:
    items = re.findall(r"<item>.*?</item>", xml, flags=re.S)
    head = xml[: xml.find("<item>")] if items else xml
    return head + "".join(items[:max_items]) + "</channel></rss>\n"


def fetch(url: str, user_agent: str) -> str:
    parts = urlsplit(url)
    robots = urllib.robotparser.RobotFileParser(f"{parts.scheme}://{parts.netloc}/robots.txt")
    robots.read()
    if not robots.can_fetch(user_agent, url):
        sys.exit(f"robots.txt disallows {url}")
    r = httpx.get(url, headers={"User-Agent": user_agent}, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="source name from config/sources.yaml")
    ap.add_argument("--from-file", type=Path, help="sanitize a saved download instead of fetching")
    args = ap.parse_args()

    cfg = load_sources()
    src = next((s for s in cfg.sources if s.name == args.source), None)
    if not src or not src.fixture:
        sys.exit(f"unknown source or no fixture path configured: {args.source}")
    if args.from_file:
        raw = args.from_file.read_text(encoding="utf-8")
    else:
        query = urlencode(src.params)
        raw = fetch(f"{src.base_url}?{query}" if query else src.base_url, cfg.defaults.user_agent)

    clean = sanitize_rss(raw) if src.fixture.endswith(".xml") else sanitize_html(raw)
    dest = FIXTURES / src.fixture
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(clean, encoding="utf-8")
    print(f"wrote {dest} ({len(clean)} bytes). Now: run the parser tests, review expected.json.")


if __name__ == "__main__":
    main()
