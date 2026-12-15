# 0006: Vacancy text is rendered as text only; HTML sinks are a SAST failure

- Status: accepted (user, 2026-12-13). Amends the SAST rule set of ADR 0004: adds a local
  semgrep rule and makes semgrep errors blocking. Thresholds are unchanged. Amended 2026-12-15
  (user, #13): no silent skips, pinned rule packs, `DOMParser`.
- Context: the Djinni parser (#2) converts a description to text only when it looks like HTML
  (a known tag or any closing tag). Detecting markup more aggressively kept deleting plain
  text such as TypeScript generics (`<T extends Foo=string>`), so an unlisted tag with no
  closing tag (`<details ontoggle=…>`) can still reach the database as text. That is safe only
  while the frontend never renders vacancy data as HTML, and nothing enforced that.

## Decision

- The frontend renders vacancy data by interpolation (`{{ }}`) only.
- A local semgrep rule, `security/semgrep/no-html-sinks.yaml`, fails the SAST gate
  (`scripts/gates/sast.sh`) on any HTML sink in `frontend/src`. The YAML is the source of
  truth for the sink list; examples: any mention of `innerHTML`/`outerHTML` (case-insensitive,
  so also `[innerHtml]`, `Renderer2.setProperty(el, 'innerHTML', …)`), `srcdoc`,
  `document.write`, `DOMParser`, `execCommand('insertHTML', …)`, `bypassSecurityTrust*`.
- `no-html-sinks.ts`/`.html` next to the rule pin its positive and negative cases;
  `semgrep --test security/semgrep` runs first in `sast.sh` and fails the gate if they drift.
- `audit.py` blocks on any semgrep error with level `error` (a rule that fails to parse, a
  missing config), so a broken rule can't silently stop running. Level `warn` for a file
  semgrep can only partly parse (Syntax/Lexical/PartialParsing) stays non-blocking; any other
  error under `frontend/src` (Timeout, OutOfMemory, …) blocks, because the HTML-sink rule may
  not have finished that file.
- No silent skips: the root `.semgrepignore` lists the only excludes (it replaces semgrep's
  built-in ignores such as `tests/`), `--max-target-bytes` is set to 5 MB on purpose, and
  `--verbose` puts skipped files in the report; `audit.py` blocks any skipped under
  `frontend/src`.
- The registry packs (`p/python`, `p/typescript`, `p/owasp-top-ten`) are pinned: their rule
  files at one `semgrep-rules` commit are listed in `security/semgrep-packs.txt`, which
  `scripts/gates/semgrep-packs.sh` regenerates. An upstream rule change reaches the gate only
  through a reviewed commit. `audit.py` strips the cache prefix: a check id is then
  `<rule file dir>.<rule id>` (e.g. `python.lang.security.audit.subprocess-shell-true`; the
  registry also puts the file name in). A waiver uses the id the gate prints.
- A real need for HTML rendering needs a sanitizer (e.g. DOMPurify) and a reviewed waiver in
  `security/allowlist.yaml`: tool `semgrep`, id `security.semgrep.no-html-sinks` (the
  path-prefixed check id), scoped by `path` to that one file. Waivers expire and must be
  renewed, so the exception stays visible.

## Consequences

- Parsers may keep the "favour keeping words" markup heuristic; the XSS control is the
  frontend rule, not the parser.
- URL and navigation sinks (`window.open(x)`, `location.href = x`,
  `Renderer2.setAttribute(el, 'href', x)`) are not in the rule. Today that is safe because
  templates bind links with `[href]`, which Angular sanitizes, the card and detail page render
  only `http(s)` vacancy URLs, and the parsers rebuild URLs on the source's own host
  (`djinni.py`, `dou.py`). A navigation API fed with vacancy data needs this rule extended first.
- The rule is a regex over source text: it flags the words even in comments, strings or a
  plain `===` comparison. That is deliberate (the frontend has no reason to touch them); a
  false positive is fixed by rewording, or waived through the allowlist.
