"""AI review records, bound to exactly what is reviewed.

  review.py record code|security   < findings.json   # staged tree (git write-tree)
  review.py record branch          < findings.json   # HEAD commit
  review.py check  code security | branch            # exit 1 unless PASS files exist

Input JSON: {"findings": [{"severity": "blocker|major|minor|nit", "file", "line", "issue", "fix"}]}
The verdict is COMPUTED here (FAIL on any blocker/major); a reviewer cannot hand in a PASS.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
DIR = ROOT / ".gates" / "reviews"
SEVERITIES = {"blocker", "major", "minor", "nit"}


def git(*a: str) -> str:
    return subprocess.check_output(["git", *a], text=True, cwd=ROOT).strip()


def target(kind: str) -> tuple[str, Path]:
    if kind == "branch":
        sha = git("rev-parse", "HEAD")
        return sha, DIR / f"branch-{sha}.json"
    tree = git("write-tree")
    return tree, DIR / f"{tree}.{kind}.json"


def record(kind: str) -> int:
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        sys.exit(f"review reply is not JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        sys.exit('review reply must be {"findings": [...]} (an empty list means no findings)')
    findings = data["findings"]
    for f in findings:
        if not isinstance(f, dict) or f.get("severity") not in SEVERITIES or not f.get("issue"):
            sys.exit(f"invalid finding (needs severity in {sorted(SEVERITIES)} and issue): {f}")
    ref, path = target(kind)
    verdict = "FAIL" if any(f["severity"] in ("blocker", "major") for f in findings) else "PASS"
    out = {
        "tree" if kind != "branch" else "head": ref,
        "type": kind,
        "verdict": verdict,
        "findings": findings,
    }
    DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(
        f"{kind} review {verdict} for {ref[:12]}: {len(findings)} finding(s)"
        f" -> {path.relative_to(ROOT)}"
    )
    for f in findings:
        print(f"  [{f['severity']}] {f.get('file', '')}:{f.get('line', '')} {f['issue']}")
    return 0 if verdict == "PASS" else 1


def check(kinds: list[str]) -> int:
    if not kinds or set(kinds) - {"code", "security", "branch"}:
        sys.exit("usage: review.py check code security | branch")
    bad = []
    for k in kinds:
        ref, path = target(k)
        if not path.exists():
            bad.append(
                f"no {k} review for {'HEAD' if k == 'branch' else 'staged tree'} {ref[:12]}"
                f" (run /gate{'-push' if k == 'branch' else ''})"
            )
            continue
        verdict = json.loads(path.read_text()).get("verdict")
        if verdict != "PASS":
            bad.append(f"{k} review for {ref[:12]} is {verdict}: fix the blocker/major findings")
    for b in bad:
        print(f"  ✘ {b}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or [""]
    if cmd == "record" and len(args) == 1 and args[0] in ("code", "security", "branch"):
        sys.exit(record(args[0]))
    if cmd == "check":
        sys.exit(check(args))
    sys.exit("usage: review.py record code|security|branch < reply.json | check KIND...")
