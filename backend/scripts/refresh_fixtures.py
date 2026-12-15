"""Fetch ONE fresh sample for a source, sanitize it, save it as its test fixture.

    uv run python -m scripts.refresh_fixtures dou-frontend
    uv run python -m scripts.refresh_fixtures dou-frontend --from-file raw.xml   # no network

Then re-run the parser tests and review the diff of expected.json by hand (never auto-accept).
"""

import argparse
import asyncio
import re
import sys
from pathlib import Path
from typing import Any

import httpx
from selectolax.lexbor import LexborHTMLParser

from app.fetchers import PoliteFetcher, fixture_path
from app.sources_config import SourcesFile, load_sources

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


def fetch(
    cfg: SourcesFile,
    url: str,
    params: dict[str, Any],
    client: httpx.AsyncClient | None = None,
) -> str:
    """The app's PoliteFetcher: robots.txt and the delay on every hop, same-origin redirects
    only, the size cap. Any refusal ends the script with its reason."""

    async def go() -> str:
        f = PoliteFetcher.from_config(cfg, client)
        try:
            return await f.get_text(url, params)
        finally:
            await f.aclose()

    try:
        return asyncio.run(go())
    except (httpx.HTTPError, OSError, RuntimeError, ValueError) as exc:  # PermissionError ⊂ OSError
        sys.exit(f"not fetched: {exc}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="source name from config/sources.yaml")
    ap.add_argument("--from-file", type=Path, help="sanitize a saved download instead of fetching")
    args = ap.parse_args(argv)

    cfg = load_sources()
    src = next((s for s in cfg.sources if s.name == args.source), None)
    if not src or not src.fixture:
        sys.exit(f"unknown source or no fixture path configured: {args.source}")
    try:
        dest = fixture_path(src.fixture)  # before any request: a bad path fetches nothing
    except ValueError as exc:
        sys.exit(str(exc))
    if args.from_file:
        raw = args.from_file.read_text(encoding="utf-8")
    else:
        raw = fetch(cfg, src.base_url, src.params)

    clean = sanitize_rss(raw) if src.fixture.endswith(".xml") else sanitize_html(raw)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(clean, encoding="utf-8")
    print(f"wrote {dest} ({len(clean)} bytes). Now: run the parser tests, review expected.json.")


if __name__ == "__main__":
    main()
