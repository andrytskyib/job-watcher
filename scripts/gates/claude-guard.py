"""Claude Code PreToolUse hook (Bash, Edit, Write). Exit 2 = blocked (stderr goes to the agent).

Fail-closed by design: rather than listing every way to hide a command, it only lets through
commands it can read.
- Command names must be plain words (no $, quotes, globs, braces): bash would expand them.
- git must be run directly: any other program whose arguments mention git is blocked, and so
  are runners that execute their input (xargs, parallel, find -exec non-readers, make -f/--eval).
- Shells/interpreters must run a script file: stdin is blocked; heredocs (unquoted operators
  only) fed to them are checked; inline code that spawns processes asks the user.
- git subcommands: read-only/index ones pass, commit and push run the gates, anything else
  (history/ref rewriting, config writes, unknown) asks. `git -c` only for color.*.
- Variables that run commands or redirect git (GIT_*, PAGER, EDITOR, LESS*, BASH_ENV...) are
  blocked, as is any assignment whose value mentions git.
- Writes to .gates or .git are blocked; changes to gates or threshold files ask the user.
- Unexpected errors block (a crashed hook would otherwise let the command run).

Second layer: the gate scripts require AI reviews whenever CLAUDECODE is set. Residual risk
(ADR 0004): scripts on disk and deliberately obfuscated inline code; review records are
trust-based. CI re-runs every deterministic gate and pushes always ask the user.
"""

from __future__ import annotations  # the hook runs on the system python3 (3.9 on macOS)

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

GATES = Path(__file__).resolve().parent  # never derive executables from env/input
ROOT = GATES.parents[1]
ALLOWED_GATES = {"pre-commit.sh", "pre-push.sh"}
GATE_TIMEOUT = 1100  # below the hook's 1200 s timeout: a hook timeout would fail open

NEVER_WRITE = re.compile(r"\.gates(/|$)|\.git(/|$)")  # anywhere in a word, incl. quoted code
ASK_WRITE = re.compile(  # gates and threshold files, matched by name from any directory
    r"(^|/)(gates(/|$)|lefthook(-local)?\.ya?ml$|allowlist\.yaml$|settings(\.local)?\.json$"
    r"|(\.claude/)?hooks(/|$)|workflows(/|$)|ci\.ya?ml$|angular\.json$|eslint\.config\.js$"
    r"|pyproject\.toml$|Makefile$)"
)
DANGER_VAR = re.compile(
    r"^(SKIP|LEFTHOOK\w*|HUSKY|GATE_NO_CACHE|AI_REVIEW|CLAUDECODE|GIT_\w+|PAGER|EDITOR|VISUAL"
    r"|LESS\w*|BASH_ENV|ENV|PROMPT_COMMAND|PATH)$"
)
PLAIN_PROG = re.compile(r"^[A-Za-z0-9_./+-]+$")
GIT_WORD = re.compile(r"\bgit\b")
SPAWN = re.compile(r"subprocess|os\.(system|popen|exec|spawn)|child_process|\bexec|\bsystem\(")
GIT_OPT_WITH_ARG = {"-C", "-c", "--config-env", "--git-dir", "--work-tree", "--namespace"}
GIT_SAFE = {
    "add", "restore", "rm", "mv", "stash", "switch", "checkout", "branch", "fetch", "diff",
    "log", "show", "status", "write-tree", "rev-parse", "ls-files", "ls-tree", "cat-file",
    "blame", "shortlog", "describe", "grep", "reflog", "remote", "help", "version", "init",
    "clone", "diff-tree", "rev-list", "show-ref", "for-each-ref", "merge-base", "check-ignore",
}  # fmt: skip
CONFIG_READ = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish"}
INTERPRETERS = SHELLS | {"python", "node", "perl", "ruby", "deno", "bun", "osascript", "php"}
INFO_FLAGS = {"--version", "-V", "-v", "--help", "-h"}
READERS = {
    "cat", "less", "head", "tail", "ls", "grep", "rg", "wc", "diff", "jq", "file", "stat", "find",
}  # fmt: skip
QUIET = READERS | {"echo", "printf", "cd", "true", "test", "["}  # may mention git as text
RUNNERS = {"xargs", "parallel"}  # execute commands built from their input
FIND_ACTIONS = {"-delete", "-fprint", "-fprint0", "-fprintf", "-fls", "-exec", "-execdir", "-ok"}
WRITERS = {
    "cp", "mv", "tee", "rm", "truncate", "ln", "chmod", "chown", "touch", "install", "rsync",
    "dd", "patch", "unlink", "rmdir", "mkdir",
}  # fmt: skip
# Wrappers run the command after them: unwrap so the real program is classified.
# Value: options that take an argument.
WRAPPERS = {
    "env": {"-u", "--unset", "-C", "--chdir"}, "command": set(), "exec": {"-a"}, "nohup": set(),
    "time": set(), "nice": {"-n"}, "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "sudo": {"-u", "-g", "-C"}, "doas": {"-u"}, "stdbuf": {"-i", "-o", "-e"},
    "caffeinate": {"-t", "-w"},
    "uv run": {"--project", "--directory", "--with", "--python", "-p", "--package", "--extra",
               "--group", "--env-file", "--index"},
    "npx": {"-p", "--package"},
}  # fmt: skip
# git run as text inside another program's arguments (watch 'git commit -n', bash -c ...)
LOOKUPS = {"which", "type", "whereis", "brew"}  # name programs without running them
# Tools whose arguments are never commands (pytest -k node, gh --title '...git...'): skipping
# them avoids false positives. Package managers only run commands via exec/x/dlx.
NON_RUNNERS = {
    "pytest", "ruff", "mypy", "gh", "ng", "prettier", "eslint", "tsc", "alembic", "uvicorn",
    "playwright", "diff-cover", "bandit", "semgrep", "pip-audit", "lefthook", "commitlint",
    "openapi-typescript", "coverage", "gitleaks",
}  # fmt: skip
PKG_MANAGERS = {"npm", "pnpm", "yarn", "uv", "bun", "pip", "pip3"}
PKG_RUN = {"exec", "x", "dlx", "run", "run-script", "explore", "tool"}
PKG_VALUE_OPTS = {
    "--prefix", "-C", "--dir", "--cwd", "--filter", "-w", "--workspace", "--directory",
    "--project", "--python", "-p", "--with", "--package", "--index", "--env-file", "--extra",
    "--group", "-c", "--call",
}  # fmt: skip
PKG_BUILTINS = {
    "install", "i", "add", "remove", "rm", "update", "up", "upgrade", "ci", "test", "t", "audit",
    "ls", "list", "outdated", "why", "store", "init", "publish", "pack", "link", "unlink",
    "prune", "config", "setup", "env", "root", "bin", "import", "rebuild", "create", "patch",
    "fetch", "dedupe", "licenses", "server", "build", "pm", "help", "start", "version",
}  # fmt: skip
INERT_MODULES = {"timeit", "pdb", "runpy", "trace", "cProfile", "profile"}  # run their args
CMD_SEPARATORS = {";", "&&", "||", "|", "&", "(", "then", "do", "--", "-exec", "-execdir"}
HEREDOC_SINKS = {"cat", "git", "tee", "gate-tool"}  # heredoc body is data for these
SEPARATORS = {";", "&&", "||", "|", "&", "(", ")"}
HEREDOC_START = re.compile(r"<<(-?)\s*(['\"]?)(\w+)\2")
SUBST = re.compile(r"`([^`]*)`|\$\(([^()]*)\)")
REDIRECT = re.compile(r"^(\d*|&)>>?$")
GATE_TOOLS = {"pre-commit.sh", "pre-push.sh", "review.py", "hygiene.py", "openapi-gen.sh"}


def block(msg: str) -> None:
    print(
        f"BLOCKED by quality gates: {msg}\nFix the cause; never bypass or weaken a gate "
        "(CLAUDE.md#gates). Threshold/rule changes need the user's approval and an ADR.",
        file=sys.stderr,
    )
    sys.exit(2)


def ask(reasons: list[str]) -> None:
    out = {"permissionDecision": "ask", "permissionDecisionReason": " ".join(reasons)}
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}))
    sys.exit(0)


def _tokens(text: str) -> list[str]:
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()")
    lex.whitespace_split = True  # '#' comments end at the end of their line
    return list(lex)


def segments(cmd: str) -> list[list[str]]:
    """Simple commands. A newline separates commands unless it sits inside quotes, so lines
    are lexed one at a time and joined only while a quote is still open."""
    segs: list[list[str]] = []
    buf = None
    for line in cmd.split("\n"):
        buf = line if buf is None else f"{buf}\n{line}"
        try:
            toks = _tokens(buf)
        except ValueError:
            continue  # quote still open: join the next line
        buf, cur = None, []
        for tok in [*toks, ";"]:
            if tok in SEPARATORS or (tok and set(tok) <= set(";&|")):  # '' is an argument
                if cur:
                    segs.append(cur)
                cur = []
            else:
                cur.append(tok)
    if buf is not None:
        raise ValueError("unbalanced quotes")
    return segs


def check_var(word: str) -> None:
    name, _, value = word.partition("=")
    if name == "PATH" and (value.startswith("$PATH:") or value.endswith(":$PATH")):
        if not GIT_WORD.search(value):
            return  # appending a directory is fine
    if name in ("VISUAL", "EDITOR", "PAGER") and re.fullmatch(r"[01]?", value):
        return  # a plain flag (e2e uses VISUAL=1), not a command
    if DANGER_VAR.match(name) or GIT_WORD.search(value):
        block(f"setting {name} can skip, redirect or hide the gates")


def program(words: list[str]) -> tuple[str, list[str]]:
    """Strips VAR=x prefixes (blocking dangerous ones); returns (basename, words)."""
    words = list(words)
    while words and re.match(r"^\w+=", words[0]):
        check_var(words.pop(0))
    if not words:
        return "", words
    if words[0] not in ("[", "[[") and not PLAIN_PROG.match(words[0]):
        block(f"command name `{words[0]}` is expanded by the shell: use a plain program name")
    prog = os.path.basename(words[0])
    return ("python" if re.match(r"^python[\d.]*$", prog) else prog), words


def unwrap(prog: str, words: list[str]) -> tuple[str, list[str]]:
    """`env -i bash`, `uv run python`, `nice -n 5 sh` -> the program actually run."""
    while words:
        key = "uv run" if words[:2] == ["uv", "run"] else prog
        if key not in WRAPPERS:
            break
        rest = words[2:] if key == "uv run" else words[1:]
        if key == "env" and any(w.startswith(("-S", "--split-string")) for w in rest):
            block("env -S runs a command from a string: use plain commands")
        while rest and (rest[0].startswith("-") or (key == "env" and "=" in rest[0])):
            opt = rest.pop(0)
            if opt.startswith("-") and re.search(r"=.*\s", opt):
                block(f"`{opt.split('=')[0]}=<command>`: run the command directly instead")
            if "=" in opt and not opt.startswith("-"):
                check_var(opt)
            elif opt in WRAPPERS[key] and rest:
                rest.pop(0)
        if key == "timeout" and rest:
            rest.pop(0)  # the duration
        prog, words = program(rest)
    return prog, words


def is_gate_tool(path: str) -> bool:
    norm = os.path.normpath(path)
    return (
        ".." not in path
        and norm.startswith("scripts/gates/")
        and (os.path.basename(norm) in GATE_TOOLS)
    )


def heredoc_operators(line: str) -> list[re.Match[str]]:
    """Unquoted, uncommented heredoc operators ($( ... ) inside double quotes counts as code)."""
    stack, found, i = [""], [], 0
    while i < len(line):
        c, top = line[i], stack[-1]
        if top == "'":
            if c == "'":
                stack.pop()
        elif c == "\\":
            i += 1
        elif top == '"' and c == '"':
            stack.pop()
        elif c == "$" and line[i + 1 : i + 2] == "(":
            stack.append("(")
            i += 1
        elif top == "(" and c == ")":
            stack.pop()
        elif top != '"' and c in "'\"":
            stack.append(c)
        elif top != '"' and c == "#" and (i == 0 or line[i - 1] in " \t;&|("):
            break
        elif top != '"' and line.startswith("<<", i) and not line.startswith("<<<", i):
            m = HEREDOC_START.match(line, i)
            if m:
                found.append(m)
                i = m.end()
                continue
        i += 1
    return found


def split_heredocs(cmd: str) -> tuple[str, list[tuple[str, str]]]:
    """Removes heredoc bodies line by line; returns (command, [(consumer program, body)])."""
    lines, out, bodies = cmd.split("\n"), [], []
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in heredoc_operators(line):
            # The command reading the heredoc: text after the last separator (no shlex: the
            # line may cut through a quote, as in -m "$(cat <<EOF).
            last = re.split(r"[|;&(`]|\$\(", line[: m.start()])[-1]
            words = [w.strip("'\"") for w in last.split()] or ["true"]
            consumer = program(words)[0]
            if any(is_gate_tool(w) for w in words[:2]):
                consumer = "gate-tool"  # e.g. review.py record <<JSON: findings are data
            body = []
            while i < len(lines) and (
                lines[i].lstrip("\t") if m.group(1) else lines[i]
            ).strip() != m.group(3):
                body.append(lines[i])
                i += 1
            i += 1  # the terminator line (an unterminated heredoc swallows the rest, as bash does)
            bodies.append((consumer, "\n".join(body)))
    return "\n".join(out), bodies


def check_git(args: list[str], asks: list[str]) -> str | None:
    """args after the git executable. Returns 'commit' / 'push' to gate, or blocks/asks."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        opt = args[i]
        if opt == "-c" or opt.startswith("--config-env"):
            key = opt.split("=", 1)[1] if "=" in opt else (args[i + 1 : i + 2] or [""])[0]
            if not key.lower().startswith("color."):
                block(f"git {opt} {key}: config overrides can run commands (only color.*)")
        elif opt.startswith("-c"):
            block("git -c<key>: config overrides can run commands")
        i += 2 if opt in GIT_OPT_WITH_ARG else 1
    if i >= len(args):
        return None
    sub, rest = args[i], args[i + 1 :]
    if sub in ("commit", "push"):
        if any(a.startswith("--no-v") and "--no-verify".startswith(a.split("=")[0]) for a in rest):
            block("--no-verify (or an abbreviation) is not allowed")
        short = [a for a in rest if re.match(r"^-[a-zA-Z]+$", a)]
        if sub == "commit" and any("n" in a for a in short):
            block("git commit -n skips hooks")
        if sub == "commit" and (any("a" in a for a in short) or "--all" in rest or _pathspec(rest)):
            block("commit -a / pathspec commits include unreviewed changes: `git add` then commit")
        if sub == "push" and (
            any(a.startswith("--force") or a == "--mirror" for a in rest)
            or any("f" in a for a in short)
            or any(a.startswith("+") for a in rest)
        ):
            block("force push is not allowed for the agent")
        return sub
    if sub == "config":
        if any(re.search(r"(?i)(alias\.|core\.hookspath|include)", a) for a in rest):
            block("git alias / core.hooksPath / include config is not allowed for the agent")
        if not CONFIG_READ & set(rest):
            asks.append(f"`git config {' '.join(rest)}` writes git config.")
        return None
    if any(a.startswith(("-O", "--open-files-in-pager", "--ext-diff")) for a in rest):
        asks.append(f"`git {sub}` with a pager/external diff option runs another program.")
    forced = {"-f", "--force", "-B", "-C", "-M", "--move"}
    if sub in ("branch", "checkout", "switch") and (
        forced & set(rest) or any(re.match(r"^-[a-zA-Z]*f", a) for a in rest)
    ):
        asks.append(f"`git {sub} {' '.join(rest)}` force-moves a branch.")
    if sub not in GIT_SAFE:
        asks.append(f"`git {sub}` can rewrite history or refs without the commit gates.")
    return None


COMMIT_OPTS_WITH_VALUE = {
    "-m", "-F", "-C", "-c", "-t", "--message", "--file", "--author", "--date", "--template",
    "--fixup", "--squash", "--cleanup", "--trailer", "--reuse-message", "--reedit-message",
}  # fmt: skip


def _pathspec(args: list[str]) -> bool:
    """True if `git commit` got file arguments (it would commit their working-tree state)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return i + 1 < len(args)
        # ponytail: shlex drops quotes, so a quoted `'>'` word before a path also reads as a
        # redirect and the path is skipped. Fine for a speed bump; track quoted tokens if needed.
        redir = re.match(r"^(\d*|&)?(>>?|<)(.*)$", a)  # `2>`, `>out`, `<in`, `>&2`
        if redir:  # a redirect, not a file: a bare operator also consumes its target word
            i += 1 if redir.group(3) else 2
            continue
        if a in COMMIT_OPTS_WITH_VALUE or (re.match(r"^-[a-zA-Z]+$", a) and a[-1] in "mFCct"):
            i += 2
            continue
        if not a.startswith("-"):
            return True
        i += 1
    return False


def redirect_targets(args: list[str]) -> list[str]:
    out, prev = [], ""
    for w in args:
        if REDIRECT.match(prev):
            out.append(w)
        elif ">" in w:
            out.append(w.rsplit(">", 1)[1].lstrip("&"))
        prev = w
    return out


def check_embedded(prog: str, args: list[str], asks: list[str], fed: set[str]) -> None:
    """Commands that `prog` runs from its arguments (npm exec, watch, script, arch, ...):
    at every command position, git is parsed like a direct call and interpreters must not
    read stdin. A commit/push run this way is blocked: it must be run directly to be gated."""
    toks: list[tuple[str, bool]] = []  # (token, at a command position)
    for a in args:
        if a.startswith("-") and "=" in a:
            a = a.split("=", 1)[1]  # --call=<command>: the value may be a command
        try:
            parts = _tokens(a) if re.search(r"\s|;|&|\|", a) else [a]
        except ValueError:
            parts = a.split()
        toks += [(t, j == 0) for j, t in enumerate(parts)]
    words = [t for t, _ in toks]
    for i, (tok, start) in enumerate(toks):
        if not (start or (i and words[i - 1] in CMD_SEPARATORS)):
            continue
        name = os.path.basename(tok)
        rest = words[i + 1 :]
        if name == "git" and check_git(rest, asks):
            block(f"git commit/push via `{prog}`: run it directly so the gates run")
        if name in INTERPRETERS or re.match(r"^python[\d.]*$", name):
            positional = [w for w in rest if not w.startswith(("-", "<", ">"))]
            if not positional and name not in fed and not (set(rest) and set(rest) <= INFO_FLAGS):
                block(f"`{name}` run by `{prog}` reads stdin, which can't be checked")


def _skip_opts(args: list[str]) -> list[str]:
    """Drops leading options (and the values of known value-taking ones)."""
    while args and args[0].startswith("-") and args[0] != "--":
        opt = args.pop(0)
        if "=" in opt and re.search(r"=.*\s", opt):
            block(f"`{opt.split('=')[0]}=<command>`: run the command directly instead")
        if opt in PKG_VALUE_OPTS and args:
            if re.search(r"\s", args[0]):
                block(f"`{opt} <command>`: run the command directly instead")
            args.pop(0)
    return args


def check_pkg_run(prog: str, args: list[str], asks: list[str]) -> None:
    """npm/pnpm/yarn/uv/bun/pip: find the subcommand past global options; when it runs
    something (exec, x, dlx, run, explore, tool run), check that command like a direct one."""
    # No list of value-taking options can be complete (npm --loglevel silent exec ...):
    # find the first run-like word anywhere instead.
    for a in args:
        if a.startswith("-") and re.search(r"=.*\s", a):
            block(f"`{a.split('=')[0]}=<command>`: run the command directly instead")
    idx = next((i for i, a in enumerate(args) if a in PKG_RUN), None)
    if idx is None:
        # pnpm/bun run an unknown subcommand as a binary (implicit exec)
        first = next((i for i, a in enumerate(args) if not a.startswith("-")), None)
        if prog not in ("pnpm", "bun") or first is None or args[first] in PKG_BUILTINS:
            return
        sub, rest = "exec", args[first:]
    else:
        sub, rest = args[idx], args[idx + 1 :]
    if sub == "tool":
        if rest[:1] != ["run"]:
            return
        rest = rest[1:]
    if sub == "explore":
        rest = rest[rest.index("--") + 1 :] if "--" in rest else []
    rest = _skip_opts(rest)
    if rest[:1] == ["--"]:
        rest = rest[1:]
    if rest and check_bash(shlex.join(rest), asks)[0]:
        block(f"git commit/push via `{prog} {sub}`: run it directly so the gates run")


def check_code(prog: str, code: str, asks: list[str]) -> None:
    """Inline interpreter code (-c/-e, heredoc): must not mention git/.gates; spawning asks."""
    if GIT_WORD.search(code) or NEVER_WRITE.search(code):
        block(f"inline {prog} code mentions git, .gates or .git: run git directly")
    if SPAWN.search(code):
        asks.append(f"inline {prog} code starts other programs.")


def check_bash(cmd: str, asks: list[str] | None = None) -> tuple[set[str], list[str]]:
    """Returns (gates to run, reasons to ask the user). Blocks on any bypass."""
    asks = [] if asks is None else asks
    gates: set[str] = set()
    cmd, bodies = split_heredocs(cmd)
    fed = set()
    for consumer, body in bodies:
        fed.add(consumer)
        if consumer in SHELLS:
            gates |= check_bash(body, asks)[0]
        elif consumer in INTERPRETERS:
            check_code(consumer, body, asks)
        elif consumer not in HEREDOC_SINKS:
            gates |= check_bash(body, asks)[0]
    for m in SUBST.finditer(cmd):
        if check_bash(m.group(1) or m.group(2) or "", asks)[0]:
            block("git commit/push inside `...` or $(...): run it directly")
    try:
        segs = segments(cmd)
    except ValueError:
        block("could not parse the command (unbalanced quotes)")
    for seg in segs:
        prog, words = unwrap(*program(seg))
        if not words:
            continue
        args = words[1:]
        if prog == "git":
            if sub := check_git(args, asks):
                gates.add(sub)
            continue
        if prog in ("unset", "export", "declare", "typeset", "readonly", "set"):
            for w in args:
                if not w.startswith("-"):
                    check_var(w if "=" in w else w + "=")
        if is_gate_tool(words[0]) or (prog == "python" and args and is_gate_tool(args[0])):
            continue
        if prog in PKG_MANAGERS:
            check_pkg_run(prog, args, asks)
        elif prog not in QUIET | LOOKUPS | INTERPRETERS | NON_RUNNERS:
            check_embedded(prog, args, asks, fed)
        if prog == "ng" and args[:1] == ["config"] and len(args) > 2 and "--get" not in args:
            asks.append("`ng config <key> <value>` rewrites angular.json (budgets, thresholds).")
        if prog in ("npm", "pnpm") and args[:2] in (["pkg", "set"], ["pkg", "delete"]):
            asks.append(f"`{prog} pkg {args[1]}` rewrites package.json.")
        if prog == "python" and "-m" in args[:-1] and args[args.index("-m") + 1] in INERT_MODULES:
            asks.append(f"`python -m {args[args.index('-m') + 1]}` runs code from its arguments.")
        if prog in ("npm", "pnpm", "yarn") and args[:1] in (["install"], ["i"], ["ci"], ["add"]):
            if any(a.startswith(("--omit", "--production", "--prod")) for a in args):
                asks.append(f"`{prog} {args[0]}` without dev dependencies removes lefthook.")
        if (
            prog in ("npm", "pnpm", "yarn")
            and args[:1]
            and args[0] in ("uninstall", "remove", "rm", "un", "r", "prune", "unlink")
        ):
            asks.append(f"`{prog} {args[0]}` may remove lefthook, which runs the git hooks.")
        root_nm = {"node_modules", str(ROOT / "node_modules")}
        if prog in ("rm", "mv") and any(
            os.path.normpath(w) in root_nm or "node_modules/lefthook" in w for w in args
        ):
            asks.append("removing node_modules uninstalls lefthook (the git hooks stop running).")
        if prog in RUNNERS:
            block(f"`{prog}` runs commands built from its input: use plain commands")
        if prog == "find":
            for i, w in enumerate(args):
                if w in ("-exec", "-execdir", "-ok", "-okdir") and (
                    os.path.basename(args[i + 1] if i + 1 < len(args) else "") not in READERS
                ):
                    block("find -exec with a non-reader: use plain commands")
        if prog == "make" and not all(
            re.match(r"^([A-Za-z0-9_][A-Za-z0-9_.-]*|[A-Z_]+=[\w./:-]*)$", a) for a in args
        ):
            block("make with options (-f, --eval, -C...): run plain `make <target>`")
        if prog in INTERPRETERS:
            for i, w in enumerate(args):
                if re.match(r"^-[a-zA-Z]*[ce]$", w) and i + 1 < len(args):
                    if prog in SHELLS:
                        gates |= check_bash(args[i + 1], asks)[0]
                    else:
                        check_code(prog, args[i + 1], asks)
            positional = [w for w in args if not w.startswith(("-", "<", ">"))]
            info_only = bool(args) and set(args) <= INFO_FLAGS
            if not positional and prog not in fed and not info_only:
                block(f"`{prog}` reading stdin can't be checked: run a script file")
        if prog == "cd" and args and ASK_WRITE.search(args[0].rstrip("/") + "/"):
            asks.append(f"cd into {args[0]} (gates).")
        if prog == "lefthook" and "uninstall" in args:
            block("uninstalling git hooks is not allowed")
        find_acts = prog == "find" and bool(FIND_ACTIONS & set(args))
        reader = prog in READERS and not find_acts
        redirects = redirect_targets(args)
        for w in redirects if reader else args + redirects:
            if NEVER_WRITE.search(w):
                block(f"{prog} touching {w}: gate evidence and .git are off limits")
        writer = (
            prog in WRITERS
            or find_acts
            or (prog in ("sed", "perl", "ruby") and any(a.startswith("-i") for a in args))
        )
        for w in args + redirects if writer else redirects:
            if ASK_WRITE.search(w):
                asks.append(f"`{prog}` writes {w} (a gate or threshold file).")
    return gates, asks


def run_gate(script: str) -> None:
    assert script in ALLOWED_GATES
    env = {**os.environ, "AI_REVIEW": "1", "GATE_NO_CACHE": "1"}
    try:
        p = subprocess.run(
            [str(GATES / script)],
            cwd=ROOT, capture_output=True, text=True, env=env, check=False, timeout=GATE_TIMEOUT,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        block(f"{script} took over {GATE_TIMEOUT}s")
    if p.returncode != 0:
        tail = "\n".join((p.stdout + p.stderr).splitlines()[-40:])
        block(f"{script} failed:\n{tail}")


def lefthook_installed() -> bool:
    lh = subprocess.run(
        ["npx", "--no-install", "lefthook", "version"],
        cwd=ROOT, capture_output=True, text=True, check=False, timeout=60,
    )  # fmt: skip
    return lh.returncode == 0


def main() -> None:
    event = json.load(sys.stdin)
    inp = event.get("tool_input") if isinstance(event, dict) else None
    if not isinstance(inp, dict):
        block("hook input has no tool_input object (failing closed)")
    if event.get("tool_name") in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        path = str(inp.get("file_path", "") or inp.get("notebook_path", ""))
        rel = os.path.relpath(path, ROOT) if os.path.isabs(path) else path
        if NEVER_WRITE.search(rel):
            block(f"{rel}: gate evidence and .git are written by git and the gates only")
        if ASK_WRITE.search(rel):
            ask([f"Editing {rel} changes a gate or threshold; that needs the user's approval."])
        return
    gates, asks = check_bash(str(inp.get("command", "")))
    if gates and not lefthook_installed():
        # The installed git hooks exit 0 when lefthook is missing: refuse to rely on them.
        block("lefthook is not installed, so the git hooks would not run: `make install`")
    if "commit" in gates:
        run_gate("pre-commit.sh")
    if "push" in gates:
        run_gate("pre-push.sh")
    if asks:  # only after every segment was checked and the gates ran
        ask([*asks, "This needs the user's approval."])


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # a crashed hook would let the command run
        block(f"guard error ({type(e).__name__}: {e}); failing closed")
