"""`python -m app.cli`: run-once, scrape, explain. In-process, so the socket guard holds."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app import cli
from app.cli import main
from app.fetchers import FixtureFetcher
from app.models import FilterDecision, FilterProfileRow, Vacancy
from app.sources_config import SourcesFile


@pytest.fixture
def dev_db(db: Session, monkeypatch: pytest.MonkeyPatch) -> Session:
    """Point the CLI's dev-DB sessions at the test DB, so jobwatcher.db is never touched."""
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(db.get_bind(), expire_on_commit=False))
    return db


def test_run_once_on_fixtures_succeeds(capsys: pytest.CaptureFixture[str]) -> None:
    # scripts/gates/integration.sh enforces the same command on push.
    assert main(["run-once", "--fixtures"]) == 0
    out = capsys.readouterr().out
    assert "dou-frontend: found 12, new 12" in out
    assert "djinni-javascript: found 11, new 11" in out
    assert "visible 23, hidden 0" in out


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


def test_explain_unknown_id(dev_db: Session, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["explain", "999"]) == 1
    assert "no vacancy with id 999" in capsys.readouterr().err


def test_explain_without_decisions(add, dev_db: Session, capsys) -> None:
    v = add()
    assert main(["explain", str(v.id)]) == 0
    assert "no filter decisions" in capsys.readouterr().out


def test_explain_prints_decision_trace(add, dev_db: Session, capsys) -> None:
    v = add(title="React Dev", company="Acme")
    p = FilterProfileRow(name="frontend", profile={}, is_active=True)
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
