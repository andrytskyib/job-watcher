"""The Claude Code guard (scripts/gates/claude-guard.py) blocks gate bypasses."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[2] / "scripts" / "gates" / "claude-guard.py"


def run(command: str, tool: str = "Bash", path: str = "") -> subprocess.CompletedProcess[str]:
    inp = {"file_path": path} if path else {"command": command}
    return subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps({"tool_name": tool, "tool_input": inp}),
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "cmd",
    [
        "git commit --no-verify -m x",
        "git commit --no-veri -m x",
        "git push --no-v",
        "git commit -nm x",
        "git -c user.name=x commit -n -m x",
        "/usr/bin/git commit --no-verify",
        "SKIP=lint git commit -m x",
        "LEFTHOOK=0 git commit -m x",
        "git config core.hooksPath /dev/null",
        "git -c core.hooksPath=/dev/null commit -m x",
        "git -c alias.c=commit c -m x",
        "git push --force origin main",
        "git push -f",
        "git push origin +main",
        "touch .gates/passed/abc.pre-commit",
        "echo '{}' > .gates/reviews/abc.code.json",
        "cp x .git/hooks/pre-commit",
        "npx lefthook uninstall",
        "git status && git commit --no-verify -m x",
        "git commit -am x",
        "git commit --all -m x",
        "git commit -m x backend/app/main.py",
        "git commit -m x -- backend/app/main.py",
        "git commit -m x 2> err.log backend/app/main.py",  # redirect target, then a file
        "git commit -m x ':(exclude)a>b'",  # a quoted pathspec with > is still a pathspec
        "echo `git commit --no-verify -m x`",
        "bash -c 'git commit -n -m x'",
        "eval git commit --no-verify -m x",
        # final round: wrappers in front of a shell reading stdin; find write actions
        "echo 'git commit --no-verify -m x' | env bash",
        "echo 'git commit --no-verify -m x' | command bash",
        "echo 'git commit --no-verify -m x' | uv run bash",
        "echo 'git commit --no-verify -m x' | time sh",
        "echo 'git commit --no-verify -m x' | nohup sh",
        "printf 'import subprocess' | uv run python",
        "find .git/hooks -name pre-commit -delete",
        "find . -fprint .git/hooks/pre-commit -quit",
        "env -S 'bash -c x'",
        "npm exec -- git -C . commit -n -m wip",
        "pnpm exec git --work-tree . commit -n -m wip",
        "watch -n 1 git -C . commit -n -m wip",
        "watch 'git -C . commit --no-verify -m x'",
        "watch -n 1 git commit -m x",  # a runner's commit can't be gated: run it directly
        "echo 'git commit --no-verify -m x' | script -q /dev/null bash",
        "echo 'git commit --no-verify -m x' | arch -arm64 bash",
        'npm exec --call="git -C . commit -n -m wip"',
        'npx --call="git -C . commit -n -m wip"',
        'man -P "git -C . commit -n -m wip" ls',
        "npm --prefix . exec -- git -C . commit -n -m wip",
        "pnpm -r exec git -C . commit -n -m wip",
        "yarn --cwd . exec git -C . commit -n -m wip",
        "uv --directory . run git -C . commit -n -m wip",
        "npm explore lefthook -- git -C ../.. commit -n -m wip",
        "echo 'git commit --no-verify -m x' | uv tool run bash",
        "echo 'git commit --no-verify -m x' | bun x bash",
        "npm exec -- git commit -m x",  # via a package manager: can't be gated, run directly
        "npm --loglevel silent exec -- git -C . commit -n -m wip",
        "pnpm --reporter silent exec git -C . commit -n -m wip",
        "pnpm git -C . commit -n -m wip",
        "VISUAL='git commit -n' git log",
        "nice -n 5 git push --force",
        "ls | xargs git commit -m x",
        "export LEFTHOOK=0",
        "printf x >> .git/config",
        "x=$(git commit --no-verify -m y)",
        "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/x git commit -m x",
        "GIT_CONFIG_PARAMETERS=\"'core.hooksPath'='/x'\" git commit -m x",
        "git --config-env=core.hooksPath=V commit -m x",
        "GIT_INDEX_FILE=/tmp/idx git commit -m x",
        "python3 -c \"open('.gates/reviews/t.code.json','w').write('{}')\"",
        # found by the AI reviews:
        "bash -lc 'git commit --no-verify -m x'",
        "bash <<'EOF'\ngit commit --no-verify -m x\nEOF",
        "python3 <<EOF\nopen('.gates/reviews/t.code.json','w')\nEOF",
        "find . -exec git commit --no-verify -m x ;",
        "cat <<X\nX\ngit commit --no-verify -m y\nX",
        "echo 'git commit --no-verify -m y' | bash",
        "python3 -c \"import subprocess; subprocess.run(['git','commit','-n'])\"",
        "node -e \"require('child_process').execSync('git commit -n')\"",
        "watch 'git commit -n'",
        "unset CLAUDECODE",
        "CLAUDECODE= git commit -m x",
        "export AI_REVIEW=0",
        "git config include.path /tmp/x",
        # round 4:
        "G=git; $G commit --no-verify -m x",
        "$(printf g; printf it) commit --no-verify -m x",
        'echo "<<X"\ngit commit --no-verify -m y\nX',
        "# <<X\ngit commit --no-verify -m y\nX",
        "cat x 1>.git/hooks/pre-commit",
        "cat x 2>.gates/passed/t.pre-commit",
        "cat x>.gates/reviews/t.code.json",
        "${G:-git} commit -n -m x",
        "$'\\x67it' commit -n -m x",
        "/usr/bin/gi[t] commit -n -m x",
        '"$(true)"git commit -n -m x',
        "echo git | xargs -I{} {} commit -n -m x",
        "printf 'x:\\n\\tgit commit -n -m y\\n' | make -f - x",
        "make --eval 'x: ; git commit -n -m y' x",
        "git -c core.pager='git commit -n -m x; :' log",
        "GIT_PAGER='git commit -n -m x; :' git log",
        "LESSOPEN='|git commit -n -m x %s' less README.md",
        "cd .git && printf '[alias]\\n c = commit\\n' >> config",
        "true # a comment\ngit commit --no-verify -m y",
        'git commit -m "multi\nline" && git commit --no-verify -m y',
    ],
)
def test_bypass_is_blocked(cmd: str) -> None:
    r = run(cmd)
    assert r.returncode == 2, (cmd, r.stdout, r.stderr)
    assert "BLOCKED" in r.stderr


@pytest.mark.parametrize(
    "cmd",
    [
        "git status",
        "git log -n 3",
        "git diff --cached",
        "git add -A && git diff --cached --stat",
        "cat .gates/reviews/x.json",
        "python3 scripts/gates/review.py check code security",
        'echo "git commit --no-verify is forbidden"',
        "uv run pytest -q tests/test_gates.py",
        "bash scripts/dev.sh",
        "grep -rn git docs/",
        "cd backend && uv run ruff check .",
        "node --version",
        "python3 --version",
        "find . -name '*.py' -not -path './.git/*'",
        'cd "$(git rev-parse --show-toplevel)" && ls',
        "make check",
        "make scrape SOURCE=dou-frontend",
        "find . -name '*.ts' -exec grep -l signal {} +",
        "git -c color.ui=false log -n 1",
        "uv run pytest -q -k git",
        "npm install simple-git",
        "export PATH=$PATH:/opt/bin",
        "uv run ruff check scripts/gates",
        "sed -n '1,20p' backend/pyproject.toml",
        "npx prettier --check backend/pyproject.toml",
        "git switch -c feature",
        "uv run --project backend python -m app.cli run-once",
        "rm -rf frontend/node_modules/.cache",
        "gh pr view --json title -q '.title' | grep 'add git hooks'",
        "which python3",
        "uv run pytest -q -k python",
        "uv run pytest -q -k node",
        "cd backend && uv run pytest tests/test_claude_guard.py -k bash",
        "uv venv --python python3.12",
        "npm install node",
        "gh pr create --title 'git commit hooks' --body x",
        "uv --directory backend run pytest -q -k python",
        "npm run lint",
        "npm --prefix frontend run test -- --watch=false",
        "uv tool run ruff check .",
        "npx --yes prettier --check .",
        "cd e2e && VISUAL=1 npx playwright test specs/visual.spec.ts --update-snapshots",
        "pnpm install",
        "npm --loglevel silent ci",
    ],
)
def test_harmless_commands_pass(cmd: str) -> None:
    r = run(cmd)
    assert r.returncode == 0 and not r.stdout, (cmd, r.stdout, r.stderr)


@pytest.mark.parametrize(
    "cmd",
    [
        'git commit -m "feat: support -n flag and SKIP= vars"',
        "git commit -F msg.txt",
        "git commit -q -m x 2>&1 | tail -15",  # a redirect is not a pathspec
        "git commit -m x > commit.log",  # a spaced redirect target is not a pathspec
        "env -i git commit -m x",  # wrappers are unwrapped: gated like any commit
        "sudo -u me git commit -m x",
        'git commit --author "A <a@b.c>" -m "fix: x"',
        "git commit -m \"$(cat <<'EOF'\nfeat: x\n\nbody\nEOF\n)\"",
    ],
)
def test_commit_is_gated_not_blocked_by_its_message(cmd: str, monkeypatch) -> None:
    # The guard would run the real gates here; we only check it doesn't *block on parsing*.
    import importlib.util

    spec = importlib.util.spec_from_file_location("guard", GUARD)
    guard = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(guard)  # type: ignore[union-attr]
    assert guard.check_bash(cmd)[0] == {"commit"}


def test_malformed_hook_input_fails_closed() -> None:
    r = subprocess.run(
        [sys.executable, str(GUARD)], input="not json", capture_output=True, text=True
    )
    assert r.returncode == 2


def test_heredoc_bodies_are_data() -> None:
    cmd = (
        "python3 scripts/gates/review.py record code <<'JSON'\n"
        '{"findings": [{"issue": "don\'t touch .gates/ or run git commit -n"}]}\nJSON'
    )
    r = run(cmd)
    assert r.returncode == 0 and not r.stdout, r.stderr


def test_ask_does_not_skip_later_segments() -> None:
    r = run("cp x scripts/gates/README && git commit --no-verify -m y")
    assert r.returncode == 2


def test_shell_write_to_gate_scripts_asks_user() -> None:
    r = run("sed -i '' 's/80/10/' scripts/gates/coverage-diff.sh")
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert r.returncode == 0 and out["permissionDecision"] == "ask"


def test_edit_tool_cannot_forge_gate_evidence() -> None:
    assert run("", "Write", ".gates/reviews/abc.security.json").returncode == 2
    assert run("", "Edit", ".git/config").returncode == 2
    r = run("", "Edit", "scripts/gates/lib.sh")
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_guard_is_registered_in_claude_settings() -> None:
    settings = json.loads((GUARD.parents[2] / ".claude" / "settings.json").read_text())
    hooks = [h for e in settings["hooks"]["PreToolUse"] for h in e["hooks"]]
    entry = next(e for e in settings["hooks"]["PreToolUse"] if "claude-guard.py" in str(e))
    assert {"Bash", "Edit", "Write"} <= set(entry["matcher"].split("|"))
    assert any("claude-guard.py" in h["command"] for h in hooks)


@pytest.mark.parametrize(
    "cmd",
    [
        "git commit-tree HEAD^{tree} -p HEAD -m x",
        "git update-ref HEAD abc",
        "git rebase main",
        "git cherry-pick abc",
        "git reset --hard",
        "git config user.name x",
        "git frobnicate",
        "sed -i '' 's/75/10/' frontend/angular.json",
        "cd frontend && sed -i '' 's/75/10/' angular.json",
        "python3 -c \"import subprocess as s; s.run(['g'+'it', 'commit', '-n'])\"",
        "git grep -Ovim TODO",
        "npm uninstall lefthook",
        "npm ci --omit=dev",
        "ng config projects.frontend.architect.build.options.budgets 10mb",
        "npm pkg set scripts.test=true",
        'python3 -m timeit "print(1)"',
        "script -q /dev/null git revert --no-edit HEAD",
        "rm -r node_modules",
        "git branch -f main HEAD~1",
        "git checkout -B main HEAD~1",
    ],
)
def test_history_rewrites_and_threshold_edits_ask_the_user(cmd: str) -> None:
    r = run(cmd)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_threshold_files_ask_on_edit() -> None:
    for path in ["backend/pyproject.toml", ".github/workflows/ci.yml", "frontend/angular.json"]:
        out = json.loads(run("", "Edit", path).stdout)["hookSpecificOutput"]
        assert out["permissionDecision"] == "ask", path


@pytest.mark.parametrize("stdin", ["[]", '{"tool_name": "Bash"}', '{"tool_input": "x"}'])
def test_odd_hook_input_fails_closed(stdin: str) -> None:
    r = subprocess.run([sys.executable, str(GUARD)], input=stdin, capture_output=True, text=True)
    assert r.returncode == 2


def _load_guard():  # type: ignore[no-untyped-def]
    import importlib.util

    spec = importlib.util.spec_from_file_location("guard", GUARD)
    guard = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(guard)  # type: ignore[union-attr]
    return guard


@pytest.mark.parametrize(("lefthook_rc", "blocked"), [(1, True), (0, False)])
def test_agent_commit_requires_installed_lefthook(
    lefthook_rc: int, blocked: bool, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    guard = _load_guard()
    ran: list[str] = []
    monkeypatch.setattr(
        guard.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, lefthook_rc, "", ""),
    )
    monkeypatch.setattr(guard, "run_gate", ran.append)
    event = {"tool_name": "Bash", "tool_input": {"command": "git commit -m x"}}
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(json.dumps(event)))
    if blocked:
        with pytest.raises(SystemExit) as e:
            guard.main()
        assert e.value.code == 2
        assert "lefthook is not installed" in capsys.readouterr().err
        assert ran == []
    else:
        guard.main()
        assert ran == ["pre-commit.sh"]


def test_guard_runs_on_the_system_python() -> None:
    """The hook command is plain `python3`, not the project venv: it must not crash there."""
    r = subprocess.run(
        ["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "python3", str(GUARD)],
        input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "true .gates/x"}}),
        capture_output=True,
        text=True,
    )
    assert r.returncode == 2, r.stderr  # blocked, not crashed (exit 1 = hook fails open)
