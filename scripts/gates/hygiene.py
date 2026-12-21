"""Hygiene gate. Staged mode checks the STAGED content (git index), not the working tree.

usage: hygiene.py [--all]
"""

import re
import subprocess
import sys

ALL = "--all" in sys.argv
MAX_BYTES = 1_000_000
SECRET_NAME = re.compile(
    r"(^|/)(\.env(\..+)?|db\.env|.*\.pem|.*\.key|id_rsa.*|id_ed25519.*|credentials\.json|.*\.p12)$"
)
SECRET_OK = re.compile(r"(^|/)\.env\.example$")
CONFLICT = re.compile(r"^(<{7}|>{7})( |$)|^={7}$", re.M)
# Debug leftovers in production code (tests and scripts may print).
# cli.py / seed.py are command-line entry points: printing is their job.
PY_PROD = re.compile(r"^backend/app/(?!cli\.py$|seed\.py$).*\.py$")
TS_PROD = re.compile(r"^frontend/src/.*(?<!\.spec)\.ts$")
PY_DEBUG = re.compile(r"^\s*(print\(|breakpoint\(\)|import pdb|pdb\.set_trace)", re.M)
TS_DEBUG = re.compile(r"\b(console\.log\(|debugger\b)")
FOCUSED = re.compile(r"\b(fit|fdescribe|xit)\(|\b(test|it|describe)\.only\(")
TEST_FILE = re.compile(r"(\.spec\.ts|^e2e/.*\.ts)$")
FIXTURE = re.compile(r"^(backend/tests/fixtures|e2e/fixtures/sources)/")  # byte-exact captures
BINARY_EXT = re.compile(r"\.(ico|png|jpe?g|gif|webp|woff2?|ttf|pdf|zip|gz|db|sqlite)$")


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def files() -> list[str]:
    out = git("ls-files") if ALL else git("diff", "--cached", "--name-only", "--diff-filter=ACMR")
    return [f for f in out.decode().splitlines() if f]


def content(path: str) -> bytes:
    return git("show", f":{path}") if not ALL else open(path, "rb").read()


def main() -> int:
    errors: list[str] = []
    for f in files():
        if SECRET_NAME.search(f) and not SECRET_OK.search(f):
            errors.append(f"{f}: secret-like file must never be committed")
            continue
        data = content(f)
        if len(data) > MAX_BYTES:
            errors.append(f"{f}: {len(data) // 1024} KB > 1 MB")
        if BINARY_EXT.search(f) or b"\0" in data[:8000]:
            continue
        text = data.decode("utf-8", errors="replace")
        if data and not data.endswith(b"\n") and not FIXTURE.search(f):
            errors.append(f"{f}: missing final newline")
        if CONFLICT.search(text):
            errors.append(f"{f}: merge-conflict marker")
        if PY_PROD.search(f) and (m := PY_DEBUG.search(text)):
            errors.append(f"{f}: debug leftover `{m.group(1)}` (use logging)")
        if TS_PROD.search(f) and (m := TS_DEBUG.search(text)):
            errors.append(f"{f}: debug leftover `{m.group(1)}`")
        if TEST_FILE.search(f) and (m := FOCUSED.search(text)):
            errors.append(f"{f}: focused/skipped test `{m.group(0)}` left in")
    for e in errors:
        print(f"  ✘ {e}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
