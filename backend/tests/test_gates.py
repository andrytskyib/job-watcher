"""Gate logic decides pass/fail, so it is tested like product code."""

import datetime as dt
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

GATES = Path(__file__).resolve().parents[2] / "scripts" / "gates"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, GATES / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    def git(*a: str) -> None:
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / "a.txt").write_text("a\n")
    git("add", "a.txt")
    git("commit", "-qm", "init")
    return tmp_path


def review(repo: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GATES / "review.py"), *args],
        cwd=repo,
        input=stdin,
        capture_output=True,
        text=True,
    )


def test_review_verdict_is_computed_from_findings(repo: Path) -> None:
    major = json.dumps({"findings": [{"severity": "major", "issue": "bug"}], "verdict": "PASS"})
    assert review(repo, "record", "code", stdin=major).returncode == 1  # claimed PASS ignored
    assert review(repo, "check", "code").returncode == 1
    minor = json.dumps({"findings": [{"severity": "minor", "issue": "naming"}]})
    assert review(repo, "record", "code", stdin=minor).returncode == 0
    assert review(repo, "record", "security", stdin='{"findings": []}').returncode == 0
    assert review(repo, "check", "code", "security").returncode == 0


def test_review_is_bound_to_the_staged_tree(repo: Path) -> None:
    review(repo, "record", "code", stdin='{"findings": []}')
    review(repo, "record", "security", stdin='{"findings": []}')
    (repo / "b.txt").write_text("b\n")
    subprocess.run(["git", "add", "b.txt"], cwd=repo, check=True)
    assert review(repo, "check", "code", "security").returncode == 1  # restaged: stale


@pytest.mark.parametrize(
    "reply",
    ["{}", '{"findings": {}}', "prose", '{"findings": [{"severity": "huge", "issue": "x"}]}'],
)
def test_malformed_review_reply_is_rejected(repo: Path, reply: str) -> None:
    assert review(repo, "record", "code", stdin=reply).returncode != 0
    assert not (repo / ".gates" / "reviews").exists() or not list(
        (repo / ".gates" / "reviews").iterdir()
    )


def test_review_check_requires_kinds(repo: Path) -> None:
    assert review(repo, "check").returncode != 0
    assert review(repo, "bogus").returncode != 0


def test_audit_missing_report_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit = load("audit")
    monkeypatch.setattr(audit, "GATES", tmp_path)
    assert audit.deps([]) and audit.sast([])  # no reports = findings, never a silent pass


@pytest.mark.parametrize(("levels", "blocking"), [(["error", "warn"], 1), (["warn"], 0), ([], 0)])
def test_audit_semgrep_error_levels(
    levels: list[str], blocking: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A broken rule or missing config (level error) blocks; partial parsing (warn) doesn't."""
    audit = load("audit")
    monkeypatch.setattr(audit, "GATES", tmp_path)
    (tmp_path / "bandit.json").write_text('{"results": []}')
    errors = [{"level": lv, "type": "Rule parse error", "message": "x"} for lv in levels]
    (tmp_path / "semgrep.json").write_text(json.dumps({"results": [], "errors": errors}))
    found = audit.sast([])
    assert len(found) == blocking
    assert all(f.startswith("semgrep error Rule parse error") for f in found)


def test_audit_allowlist_expiry_and_waivers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audit = load("audit")
    (tmp_path / "security").mkdir()
    past, future = dt.date.today() - dt.timedelta(days=1), dt.date.today() + dt.timedelta(days=30)
    (tmp_path / "security/allowlist.yaml").write_text(
        f"entries:\n- {{tool: npm, id: GHSA-1, reason: ok, expires: {future}}}\n"
        f"- {{tool: npm, id: GHSA-2, reason: old, expires: {past}}}\n- {{tool: npm, id: GHSA-3}}\n"
        f"- {{tool: semgrep, id: security.semgrep.no-html-sinks, reason: x, expires: {future}}}\n"
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    entries, errors = audit.load_allowlist()
    assert len(errors) == 3  # expired + missing reason/expiry + HTML-sink waiver without path
    assert audit.waived(entries, "npm", {"GHSA-1"})
    assert not audit.waived(entries, "pip-audit", {"GHSA-1"})


def test_hygiene_flags_staged_problems(repo: Path) -> None:
    (repo / "backend/app").mkdir(parents=True)
    (repo / "backend/app/x.py").write_text("print('debug')\n")
    (repo / "conflict.txt").write_text("<<<<<<< HEAD\na\n=======\nb\n>>>>>>> x\n")
    (repo / ".env").write_text("TOKEN=1\n")
    (repo / "nonl.txt").write_text("no newline")
    (repo / "a.spec.ts").write_text("it.only('x', () => {});\n")
    subprocess.run(["git", "add", "-A", "-f"], cwd=repo, check=True)
    r = subprocess.run(
        [sys.executable, str(GATES / "hygiene.py")], cwd=repo, capture_output=True, text=True
    )
    assert r.returncode == 1
    for needle in ["debug leftover", "merge-conflict", "secret-like", "final newline", "focused"]:
        assert needle in r.stderr, needle


def test_unit_gate_frontend_includes(repo: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    """Regression: a changed .ts became `x.ts.ts`, and a spec-less file made ng test fail."""
    app = repo / "frontend/src/app"
    app.mkdir(parents=True)
    for name in ["api.types.ts", "a.ts", "a.html", "a.spec.ts", "b.ts"]:
        (app / name).write_text("export {};\n")
    (app / "c.spec.ts").write_text("import { b } from './b';\n")
    bin_dir = tmp_path_factory.mktemp("bin")
    log = bin_dir / "npx.log"
    npx = bin_dir / "npx"  # fake: records its args, writes the coverage file unit.sh copies
    npx.write_text(
        f'#!/bin/sh\necho "$@" > "{log}"\n'
        "mkdir -p coverage/frontend && touch coverage/frontend/cobertura-coverage.xml\n"
    )
    npx.chmod(0o755)
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(repo)}

    def ng_args(*files: str) -> str:
        subprocess.run(["git", "reset", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "add", *(f"frontend/src/app/{f}" for f in files)], cwd=repo)
        r = subprocess.run(
            ["bash", str(GATES / "unit.sh")], cwd=repo, env=env, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stderr
        return log.read_text().strip()

    # No spec covers it: the whole suite runs with coverage on the file, so 0% fails there.
    assert ng_args("api.types.ts").endswith(
        "ng test --watch=false --coverage --coverage-include src/app/api.types.ts"
    )
    # Own spec; a template maps to its component; a spec importing the file; a staged spec.
    assert "--include app/a.ts --coverage-include src/app/a.ts" in ng_args("a.ts")
    assert "--include app/a.ts --coverage-include src/app/a.ts" in ng_args("a.html")
    assert "--include app/c.spec.ts --coverage-include src/app/b.ts" in ng_args("b.ts")
    # A staged spec is measured on its own source (ADR 0008); without one, on everything.
    assert ng_args("a.spec.ts").endswith(
        "--coverage --include app/a.spec.ts --coverage-include src/app/a.ts"
    )
    assert ng_args("c.spec.ts").endswith("--coverage --include app/c.spec.ts")
