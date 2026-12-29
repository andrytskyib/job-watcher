"""`python -m app.cli`: run-once, scrape, explain. In-process, so the socket guard holds."""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app import cli
from app.cli import main
from app.db import make_engine
from app.fetchers import FixtureFetcher
from app.models import FilterDecision, FilterProfileRow, User, Vacancy
from app.services.passwords import verify
from app.sources_config import SourcesFile


@pytest.fixture(autouse=True)
def _own_runonce_db(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never drop the DB of a concurrent `make run-once` or integration gate."""
    monkeypatch.setattr(cli, "RUNONCE_DB", "runonce_unit")


@pytest.fixture
def dev_db(db: Session, monkeypatch: pytest.MonkeyPatch) -> Session:
    """Point the CLI's dev-DB sessions at the test DB, so DATABASE_URL's is never touched."""
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(db.get_bind(), expire_on_commit=False))
    return db


def test_run_once_on_fixtures_succeeds(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_dev_db() -> Session:
        pytest.fail("--fixtures opened the dev DB")

    monkeypatch.setattr(cli, "SessionLocal", no_dev_db)
    # scripts/gates/integration.sh enforces the same command on push.
    assert main(["run-once", "--fixtures"]) == 0
    out = capsys.readouterr().out
    assert "dou-frontend: found 12, new 12" in out
    assert "djinni-javascript: found 11, new 11" in out
    assert "visible 23, hidden 0" in out


def test_run_once_on_fixtures_never_notifies(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fixture run's throwaway DB makes every row new: it must not reach Telegram."""
    from app.services import notifier

    async def boom(*_: object) -> None:
        pytest.fail("fixture run notified")

    monkeypatch.setattr(notifier, "notify", boom)
    assert main(["run-once", "--fixtures"]) == 0


def test_run_once_on_fixtures_disposes_its_throwaway_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engines: list[Engine] = []

    def tracked(*a: Any, **k: Any) -> Engine:
        engines.append(make_engine(*a, **k))
        return engines[-1]

    monkeypatch.setattr(cli, "make_engine", tracked)
    disposed: list[Engine] = []
    monkeypatch.setattr(Engine, "dispose", lambda self, close=True: disposed.append(self))
    assert main(["run-once", "--fixtures"]) == 0
    assert disposed == engines and len(engines) == 1


def test_run_once_uses_dev_db_and_polite_fetcher(
    dev_db: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closed: list[bool] = []

    class StubFetcher(FixtureFetcher):
        @classmethod
        def from_config(cls, cfg: SourcesFile) -> "StubFetcher":
            return cls(cfg)

        async def aclose(self) -> None:
            closed.append(True)

    monkeypatch.setattr(cli, "PoliteFetcher", StubFetcher)
    assert main(["run-once"]) == 0
    assert closed == [True]
    assert dev_db.query(Vacancy).count() == 23
    assert "visible 23, hidden 0" in capsys.readouterr().out


def test_run_once_exits_1_on_source_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def broken(self: FixtureFetcher, url: str, params: object = None) -> str:
        raise ValueError("boom")

    monkeypatch.setattr(FixtureFetcher, "get_text", broken)
    assert main(["run-once", "--fixtures"]) == 1
    assert "dou-frontend: ERROR boom" in capsys.readouterr().out


def test_scrape_prints_parsed_vacancies(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scrape", "dou-frontend", "--fixtures"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "12 vacancies"
    assert len(lines) == 13


def test_scrape_unknown_source_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scrape", "nope", "--fixtures"]) == 2
    assert "unknown source: nope" in capsys.readouterr().err


def test_explain_unknown_id(
    user: User, dev_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["explain", "999"]) == 1
    assert "no vacancy with id 999" in capsys.readouterr().err


def test_explain_without_decisions(
    user: User, add: Callable[..., Vacancy], dev_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    v = add()
    assert main(["explain", str(v.id)]) == 0
    assert "no filter decisions" in capsys.readouterr().out


def test_explain_says_a_job_has_expired(
    user: User, add: Callable[..., Vacancy], dev_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    live, gone = add(), add(expires_at=datetime(2026, 1, 2))
    assert main(["explain", str(live.id)]) == 0
    assert "expired" not in capsys.readouterr().out
    assert main(["explain", str(gone.id)]) == 0
    assert "expired 2026-01-02" in capsys.readouterr().out


def test_explain_prints_decision_trace(
    user, add: Callable[..., Vacancy], dev_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    v = add(title="React Dev", company="Acme")
    p = FilterProfileRow(user_id=user.id, name="frontend", profile={}, is_active=True)
    dev_db.add(p)
    dev_db.flush()
    results = [
        {"filter": "category", "verdict": "MATCH", "hard": True, "reason": "frontend"},
        {"filter": "salary", "verdict": "UNKNOWN", "hard": True, "reason": "not stated"},
    ]
    dev_db.add(
        FilterDecision(
            vacancy_id=v.id,
            profile_id=p.id,
            visible=True,
            score=70,
            results=results,
            profile_version=1,
        )
    )
    dev_db.commit()
    assert main(["explain", str(v.id)]) == 0
    out = capsys.readouterr().out
    assert "React Dev — Acme" in out
    assert "profile frontend: visible, score 70" in out
    assert "salary" in out and "UNKNOWN" in out and "not stated" in out
    assert "unverified: salary" in out
    assert "unverified: category" not in out


def test_explain_is_per_user(
    add: Callable[..., Vacancy],
    make_user: Callable[..., User],
    dev_db: Session,
    capsys: pytest.CaptureFixture[str],
) -> None:
    v = add()
    assert main(["explain", str(v.id)]) == 1
    assert "run create-admin" in capsys.readouterr().err
    for name in ("ann", "bob"):
        u = make_user(f"{name}@x.io")
        p = FilterProfileRow(user_id=u.id, name=f"{name}'s", profile={}, is_active=True)
        dev_db.add(p)
        dev_db.flush()
        dev_db.add(
            FilterDecision(
                vacancy_id=v.id, profile_id=p.id, visible=True, score=1, profile_version=1
            )
        )
    dev_db.commit()
    for args, shown, not_shown in (
        ([], "ann's", "bob's"),
        (["--user", "Bob@x.io"], "bob's", "ann's"),
    ):
        assert main(["explain", str(v.id), *args]) == 0
        out = capsys.readouterr().out
        assert shown in out and not_shown not in out
    assert main(["explain", str(v.id), "--user", "no@x.io"]) == 1
    assert "no user no@x.io" in capsys.readouterr().err


def test_explain_strips_terminal_control_chars(
    user: User, add: Callable[..., Vacancy], dev_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    v = add(title="Dev \x1b]8;;evil\x07link\u202e", company="Acme\r\nFake line")
    dev_db.commit()
    assert main(["explain", str(v.id)]) == 0
    out = capsys.readouterr().out
    assert not {"\x1b", "\x07", "\u202e", "\r"} & set(out)
    assert f"#{v.id} Dev ]8;;evil link — Acme Fake line" in out


def _type_passwords(monkeypatch: pytest.MonkeyPatch, *typed: str) -> None:
    answers = iter(typed)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(answers))


def test_create_admin(
    dev_db: Session, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _type_passwords(monkeypatch, "a long password", "a long password")
    assert main(["create-admin", " Me@X.io "]) == 0
    assert "admin me@x.io created" in capsys.readouterr().out
    u = dev_db.query(User).one()
    assert (u.email, u.role, u.is_active) == ("me@x.io", "admin", True)
    assert verify("a long password", u.password_hash)
    _type_passwords(monkeypatch, "a long password", "a long password")
    assert main(["create-admin", "me@x.io"]) == 1
    assert "already has an account" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("email", "typed", "error"),
    [
        ("nope", [], "not an email address"),
        ("a@x.io", ["short"], "12 to 128 characters"),
        ("a@x.io", ["a long password", "another password"], "don't match"),
    ],
)
def test_create_admin_refuses(
    dev_db: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    email: str,
    typed: list[str],
    error: str,
) -> None:
    _type_passwords(monkeypatch, *typed)
    assert main(["create-admin", email]) == 1
    assert error in capsys.readouterr().err
    assert dev_db.query(User).count() == 0
