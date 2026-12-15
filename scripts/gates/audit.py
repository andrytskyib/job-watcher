"""Evaluate audit (deps) or SAST reports in .gates/ against security/allowlist.yaml.

usage (from backend/, needs PyYAML): uv run python ../scripts/gates/audit.py deps|sast
"""

import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
GATES = ROOT / ".gates"
# The local HTML-sink rule; its check id gets the --config path as a prefix, so match the end.
SINKS_RULE = "no-html-sinks"
# sast.sh runs the pinned packs from .gates/semgrep-packs; with that prefix stripped a check id
# is <rule file dir>.<rule id>, e.g. python.lang.security.audit.eval-detected (the registry
# also has the file name in it). Waivers use the id the gate prints.
PACKS_PREFIX = "gates.semgrep-packs."
# Every file here must reach the HTML-sink rule (ADR 0006).
SINK_SCOPE = "frontend/src/"


def load_allowlist() -> tuple[list[dict[str, Any]], list[str]]:
    data = yaml.safe_load((ROOT / "security/allowlist.yaml").read_text()) or {}
    entries, errors = data.get("entries") or [], []
    today = dt.date.today()
    for e in entries:
        if not e.get("reason") or not e.get("expires") or not e.get("id") or not e.get("tool"):
            errors.append(f"allowlist entry needs tool, id, reason, expires: {e}")
        elif str(e["id"]).endswith(SINKS_RULE) and not e.get("path"):
            errors.append(f"an HTML-sink waiver must name one file in `path` (ADR 0006): {e}")
        elif dt.date.fromisoformat(str(e["expires"])) < today:
            errors.append(f"allowlist entry expired {e['expires']}: {e['tool']} {e['id']}")
    return entries, errors


def waived(entries: list[dict[str, Any]], tool: str, ids: set[str], path: str = "") -> bool:
    return any(
        e["tool"] == tool and e["id"] in ids and (not e.get("path") or e["path"] == path)
        for e in entries
    )


def read(name: str) -> Any:
    p = GATES / name
    return json.loads(p.read_text()) if p.exists() and p.stat().st_size else None


def deps(entries: list[dict[str, Any]]) -> list[str]:
    found = []
    pip = read("pip-audit.json")
    if pip is None:
        found.append("pip-audit produced no report (did it crash?)")
    for d in (pip or {}).get("dependencies", []):
        for v in d.get("vulns", []):  # pip-audit has no severity: every known vuln blocks
            if not waived(entries, "pip-audit", {v["id"], *v.get("aliases", [])}):
                found.append(
                    f"pip-audit {d['name']} {d['version']}: {v['id']} fix {v.get('fix_versions')}"
                )
    npm = read("npm-audit.json")
    if npm is None:
        found.append("npm audit produced no report")
    for name, v in (npm or {}).get("vulnerabilities", {}).items():
        if v.get("severity") not in ("high", "critical"):
            continue
        ids = {
            str(x.get("url", "")).rsplit("/", 1)[-1]
            for x in v.get("via", [])
            if isinstance(x, dict)
        }
        if not waived(entries, "npm", ids | {name}):
            found.append(f"npm {name}: {v['severity']} {sorted(ids)}")
    return found


def sast(entries: list[dict[str, Any]]) -> list[str]:
    found = []
    bandit = read("bandit.json")
    if bandit is None:
        found.append("bandit produced no report")
    for r in (bandit or {}).get("results", []):
        if r["issue_severity"] == "LOW" or r["issue_confidence"] == "LOW":
            continue
        path = str(Path(r["filename"]).resolve().relative_to(ROOT))
        if not waived(entries, "bandit", {r["test_id"]}, path):
            found.append(f"bandit {r['test_id']} {path}:{r['line_number']} {r['issue_text']}")
    sg = read("semgrep.json")
    if sg is None:
        found.append("semgrep produced no report: see .gates/semgrep.log (rule packs need network)")
    # A rule that fails to parse, or a missing config, still leaves a report; level "error"
    # means some rules did not run. Other errors are level "warn": a parse error is harmless to
    # the regex HTML-sink rule, but any other (Timeout, OutOfMemory, …) under SINK_SCOPE means
    # that rule may not have finished the file.
    for e in (sg or {}).get("errors", []):
        parse = any(t in str(e.get("type")) for t in ("Syntax", "Lexical", "PartialParsing"))
        unfinished = str(e.get("path")).startswith(SINK_SCOPE) and not parse
        if e.get("level") == "error" or unfinished:
            where = f" {e['path']}" if e.get("path") else ""
            found.append(f"semgrep error {e.get('type')}{where}: {str(e.get('message'))[:200]}")
    # Listed with --verbose (always, even when empty): a file under SINK_SCOPE that semgrep
    # skipped (too big, ignored) never reached the HTML-sink rule.
    if sg is not None and "skipped" not in sg.get("paths", {}):
        found.append("semgrep report lists no skipped paths: run it with --verbose (sast.sh)")
    for s in (sg or {}).get("paths", {}).get("skipped", []):
        if str(s.get("path")).startswith(SINK_SCOPE):
            found.append(f"semgrep skipped {s.get('path')} ({s.get('reason')})")
    for r in (sg or {}).get("results", []):
        if r["extra"].get("severity") not in ("ERROR", "WARNING"):
            continue
        check = r["check_id"].removeprefix(PACKS_PREFIX)
        if not waived(entries, "semgrep", {check}, r["path"]):
            found.append(f"semgrep {check} {r['path']}:{r['start']['line']}")
    return found


def main() -> int:
    entries, errors = load_allowlist()
    errors += deps(entries) if sys.argv[1] == "deps" else sast(entries)
    for e in errors:
        print(f"  ✘ {e}", file=sys.stderr)
    print(f"{sys.argv[1]}: {len(errors)} blocking finding(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
