"""Dev entry points: `python -m app.cli run-once [--fixtures]`, `... scrape NAME`."""

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run-once", help="run the whole pipeline once and print a summary")
    run.add_argument("--fixtures", action="store_true", help="read fixtures, no network")
    scrape = sub.add_parser("scrape", help="run one source and print parsed vacancies")
    scrape.add_argument("name", help="source name from config/sources.yaml")
    scrape.add_argument("--fixtures", action="store_true")
    p.parse_args(argv)
    # TODO(next task): wire to app.pipeline.run_once / a single scraper.
    print("not implemented yet: see app/pipeline.py", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
