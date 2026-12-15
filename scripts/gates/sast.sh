#!/usr/bin/env bash
# SAST: bandit on backend/app, semgrep (Python, TypeScript, OWASP Top 10, plus the local rules
# in security/semgrep/, ADR 0006). Findings may only be waived through security/allowlist.yaml
# (see audit.py).
. "$(dirname "$0")/lib.sh"
rm -f .gates/bandit.json .gates/semgrep.json .gates/semgrep.log  # no stale reports
# Local rules must still catch the sinks pinned in their test targets (fails the gate if not).
uvx --quiet semgrep==1.189.0 --test --metrics=off security/semgrep
(cd backend && uv run --quiet bandit -q -r app -f json -o "$ROOT/.gates/bandit.json") || true

# The registry packs, as the rule files of one semgrep-rules commit listed in
# security/semgrep-packs.txt: upstream changes reach the gate only through a reviewed manifest
# commit (scripts/gates/semgrep-packs.sh). Downloaded once per commit.
manifest=security/semgrep-packs.txt
sha=$(sed -n 's/^sha //p' "$manifest")
[[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo "sast: no commit sha in $manifest" >&2; exit 1; }
files=$(grep -cv -e '^#' -e '^sha ' "$manifest")
[ "$files" -ge 400 ] || { echo "sast: $manifest lists only $files rule files" >&2; exit 1; }
packs=.gates/semgrep-packs
key=$(shasum -a 256 "$manifest" | cut -d' ' -f1)  # the whole list, not only the commit
if [ "$(cat "$packs/.key" 2>/dev/null)" != "$key" ]; then
  rm -rf "$packs" && mkdir -p "$packs"
  # https only (redirects too), bounded: a stalled download must not hang the gate.
  curl --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time 300 \
    --max-filesize 200000000 --retry 3 -fsSL -o .gates/semgrep-rules.tgz \
    "https://codeload.github.com/semgrep/semgrep-rules/tar.gz/$sha"
  grep -v -e '^#' -e '^sha ' "$manifest" | sed "s|^|semgrep-rules-$sha/|" >.gates/semgrep-rules.list
  tar -xzf .gates/semgrep-rules.tgz -C "$packs" --strip-components 1 -T .gates/semgrep-rules.list
  rm .gates/semgrep-rules.tgz .gates/semgrep-rules.list
  echo "$key" >"$packs/.key"
fi
got=$(find "$packs" -name '*.y*ml' | wc -l | tr -d ' ')
[ "$got" = "$files" ] || { echo "sast: $got of $files rule files in $packs" >&2; exit 1; }

# Excludes live in .semgrepignore only. --verbose lists skipped files in the report (audit.py
# fails on any under frontend/src); 5 MB is far above any source file here, on purpose.
uvx --quiet semgrep==1.189.0 scan --metrics=off --verbose --json -o .gates/semgrep.json \
  --max-target-bytes 5000000 --config "$packs" --config security/semgrep \
  backend/app frontend/src e2e scripts 2>.gates/semgrep.log || true
[ -s .gates/semgrep.json ] || tail -n 20 .gates/semgrep.log >&2
(cd backend && uv run --quiet python "$GATES/audit.py" sast)
