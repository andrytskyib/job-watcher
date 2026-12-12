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


def test_audit_allowlist_expiry_and_waivers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audit = load("audit")
    (tmp_path / "security").mkdir()
    past, future = dt.date.today() - dt.timedelta(days=1), dt.date.today() + dt.timedelta(days=30)
    (tmp_path / "security/allowlist.yaml").write_text(
        f"entries:\n- {{tool: npm, id: GHSA-1, reason: ok, expires: {future}}}\n"
        f"- {{tool: npm, id: GHSA-2, reason: old, expires: {past}}}\n- {{tool: npm, id: GHSA-3}}\n"
    )
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    entries, errors = audit.load_allowlist()
    assert len(errors) == 2  # expired + missing reason/expiry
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
