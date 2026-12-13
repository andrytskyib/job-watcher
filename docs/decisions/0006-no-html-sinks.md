# 0006: Vacancy text is rendered as text only; HTML sinks are a SAST failure

- Status: accepted (user, 2026-12-13). Supersedes the SAST rule set of ADR 0004: adds a local
  semgrep rule and makes semgrep errors blocking. Thresholds are unchanged.
- Context: the Djinni parser (#2) converts a description to text only when it looks like HTML
  (a known tag or any closing tag). Detecting markup more aggressively kept deleting plain
  text such as TypeScript generics (`<T extends Foo=string>`), so an unlisted tag with no
  closing tag (`<details ontoggle=…>`) can still reach the database as text. That is safe only
  while the frontend never renders vacancy data as HTML, and nothing enforced that.

## Decision

- The frontend renders vacancy data by interpolation (`{{ }}`) only.
- A local semgrep rule, `security/semgrep/no-html-sinks.yaml`, fails the SAST gate
  (`scripts/gates/sast.sh`) on any HTML sink in `frontend/src`. The YAML is the source of
  truth for the sink list: any mention of `innerHTML`/`outerHTML` (case-insensitive, so also
  `[innerHtml]`, `['innerHTML']`, `Renderer2.setProperty`), `srcdoc`, `setHTMLUnsafe`,
  `createContextualFragment`, `insertAdjacentHTML`, `document.write`, `bypassSecurityTrust*`
  and `DomSanitizer`.
- `no-html-sinks.ts`/`.html` next to the rule pin its positive and negative cases;
  `semgrep --test security/semgrep` runs first in `sast.sh` and fails the gate if they drift.
- `audit.py` blocks on any semgrep error with level `error` (a rule that fails to parse, a
  missing config), so a broken rule can't silently stop running. Level `warn` (a target file
  semgrep can only partly parse) stays non-blocking.
- A real need for HTML rendering needs a sanitizer (e.g. DOMPurify) and a reviewed waiver in
  `security/allowlist.yaml`: tool `semgrep`, id `security.semgrep.no-html-sinks` (the
  path-prefixed check id), scoped by `path` to that one file. Waivers expire and must be
  renewed, so the exception stays visible.

## Consequences

- Parsers may keep the "favour keeping words" markup heuristic; the XSS control is the
  frontend rule, not the parser.
- The rule is a regex over source text: it flags the words even in comments, strings or a
  plain `===` comparison. That is deliberate (the frontend has no reason to touch them); a
  false positive is fixed by rewording, or waived through the allowlist.
