#!/usr/bin/env bash
# Regenerate security/semgrep-packs.txt: the rule files behind the registry packs that sast.sh
# runs (p/python, p/typescript, p/owasp-top-ten), pinned to the newest semgrep-rules commit
# (ADR 0006). Network. Review the diff, then commit it through the gates like any rule change.
. "$(dirname "$0")/lib.sh"
get() { curl --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time 300 \
  --max-filesize 200000000 --retry 3 -fsSL "$@"; }
sha=$(get -H 'Accept: application/vnd.github.sha' \
  https://api.github.com/repos/semgrep/semgrep-rules/commits/develop)
[[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo "no commit sha from GitHub: $sha" >&2; exit 1; }
tmp=$(mktemp -d)
trap 'rm -r "$tmp"' EXIT
get -o "$tmp/rules.tgz" "https://codeload.github.com/semgrep/semgrep-rules/tar.gz/$sha"
tar -tzf "$tmp/rules.tgz" | sed 's|^[^/]*/||' >"$tmp/files"
for p in python typescript owasp-top-ten; do get "https://semgrep.dev/c/p/$p"; done |
  sed -n 's/^- id: //p' | sort -u | while read -r id; do
    # A rule id is <file path with dots>.<rule name>, lowercased by the registry. Exact match.
    f=$(printf %s "${id%.*}" | tr . /)
    grep -iFx -e "$f.yaml" -e "$f.yml" "$tmp/files" ||
      { echo "no rule file for $id at $sha" >&2; exit 1; }
  done | sort -u >"$tmp/list"
# A changed registry format would match no ids and write an empty pin; sast.sh needs ≥ 400.
n=$(wc -l <"$tmp/list" | tr -d ' ')
[ "$n" -ge 400 ] || { echo "only $n rule files found: registry format changed?" >&2; exit 1; }
out=security/semgrep-packs.txt
printf '# Rule files of the semgrep registry packs p/python, p/typescript, p/owasp-top-ten,\n' >"$out"
printf '# pinned to one semgrep-rules commit (ADR 0006). Regenerate: scripts/gates/semgrep-packs.sh\n' >>"$out"
printf 'sha %s\n' "$sha" >>"$out"
cat "$tmp/list" >>"$out"
echo "$out: $n rule files at $sha"
