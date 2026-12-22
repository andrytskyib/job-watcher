import asyncio
import json
import logging
from collections.abc import Callable
from datetime import datetime

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.auth import first_admin
from app.config import settings
from app.models import FilterProfileRow, Vacancy
from app.services import notifier

Sent = list[dict[str, object]]
pytestmark = pytest.mark.usefixtures("user")  # the first admin: who gets the messages


@pytest.fixture
def tg(monkeypatch: pytest.MonkeyPatch) -> Callable[..., tuple[httpx.MockTransport, Sent]]:
    """Configures the bot; returns (transport, sent message bodies)."""
    monkeypatch.setattr(settings, "telegram_bot_token", SecretStr("123:abc"))
    monkeypatch.setattr(settings, "telegram_chat_id", "42")
    monkeypatch.setattr(notifier, "SEND_GAP", 0)

    def make(status: int = 200) -> tuple[httpx.MockTransport, Sent]:
        sent: Sent = []

        def handle(req: httpx.Request) -> httpx.Response:
            assert req.url.path == "/bot123:abc/sendMessage"
            sent.append(json.loads(req.content))
            code = status if len(sent) == 1 else 200  # only the first send fails
            return httpx.Response(code, json={"ok": code == 200})

        return httpx.MockTransport(handle), sent

    return make


def profile(db: Session, name: str, notify: bool = True, **rules: object) -> None:
    owner = first_admin(db)
    assert owner is not None
    p = {"name": name, **rules}
    db.add(FilterProfileRow(user_id=owner.id, name=name, notify=notify, profile=p))
    db.commit()


def run(
    db: Session,
    rows: list[Vacancy],
    transport: httpx.MockTransport,
    seen_since: datetime | None = None,
) -> None:
    asyncio.run(notifier.notify(db, rows, transport, seen_since=seen_since))


def test_one_batched_message_per_notify_profile(db, add, tg):
    profile(db, "py", exclude_keywords=["java"])
    profile(db, "all")
    profile(db, "quiet", notify=False)
    profile(db, "none", exclude_keywords=["dev"])  # hides both: no message
    rows = [add("Python Dev"), add("Java Dev", company="Oracle")]
    transport, sent = tg()
    run(db, rows, transport)
    assert [m["chat_id"] for m in sent] == ["42", "42"]
    by_head = {str(m["text"]).split("\n")[0]: str(m["text"]) for m in sent}
    assert set(by_head) == {"Job Watcher · py: 1 new", "Job Watcher · all: 2 new"}
    assert "Python Dev — Acme\nhttps://x" in by_head["Job Watcher · py: 1 new"]
    assert "Java" not in by_head["Job Watcher · py: 1 new"]
    assert "parse_mode" not in sent[0]  # untrusted titles: plain text


def test_same_job_from_two_sources_is_listed_once_by_the_row_the_profile_shows(db, add, tg):
    profile(db, "remote", work_format={"remote_ok": True, "hybrid_ok": False, "office_ok": False})
    office = add("Python Dev", source="dou", work_format="office")
    remote = add("Python Dev", source="djinni", work_format="remote")
    also = add("Python Dev", source="linkedin", work_format="remote")
    transport, sent = tg()
    run(db, [office, remote, also], transport)
    assert [str(m["text"]).split("\n")[0] for m in sent] == ["Job Watcher · remote: 1 new"]


def test_a_job_the_profile_already_saw_is_not_news(db, add, tg):
    profile(db, "remote", work_format={"remote_ok": True, "hybrid_ok": False, "office_ok": False})
    profile(db, "all")
    old_office = add("Python Dev", source="dou", work_format="office")
    stale = add("Go Dev", source="dou", last_seen_at=datetime(2026, 1, 1))
    new = [add("Python Dev", source="djinni", work_format="remote"), add("Go Dev", "Acme")]
    transport, sent = tg()
    run(db, new, transport, seen_since=datetime(2026, 6, 1))
    heads = sorted(str(m["text"]).split("\n")[0] for m in sent)
    # "all" saw the office twin: only Go Dev (its twin is outside the window) is news.
    # "remote" never showed the office row: the remote posting is news to it.
    assert heads == ["Job Watcher · all: 1 new", "Job Watcher · remote: 2 new"]
    assert old_office.id and stale.id


def test_no_new_vacancies_no_message(db, tg):
    profile(db, "all")
    transport, sent = tg()
    run(db, [], transport)
    assert sent == []


def test_length_limit_cuts_with_more_line(db, add):
    rows = [add("Senior Python Developer " + "x" * 200) for _ in range(40)]
    text = notifier.message("p", rows)
    assert len(text) <= notifier.MAX_CHARS
    shown = text.count("https://x")
    assert 0 < shown < 40
    assert text.endswith(f"+{40 - shown} more")
    assert text.startswith("Job Watcher · p: 40 new")


def test_message_strips_control_chars_and_non_web_links(db, add):
    rows = [add("Dev\nInjected", company="A\x1bB"), add("Two")]
    rows[1].url = "tg://resolve?domain=x"
    assert not notifier._web_url("https://\x00")  # httpx.InvalidURL
    text = notifier.message("p\n\u202e", rows)
    assert text == "Job Watcher · p: 2 new\n\nDev Injected — A B\nhttps://x\n\nTwo — Acme"


def test_missing_config_is_off_with_one_log_line(db, add, monkeypatch, caplog):
    monkeypatch.setattr(settings, "telegram_bot_token", None)
    monkeypatch.setattr(notifier, "_logged_off", False)
    profile(db, "all")
    calls: list[httpx.Request] = []
    transport = httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200))
    with caplog.at_level(logging.INFO, "app.services.notifier"):
        run(db, [add()], transport)
        run(db, [add()], transport)
    assert calls == []
    assert [r.message for r in caplog.records] == [
        "Telegram notifications off: TELEGRAM_BOT_TOKEN / _CHAT_ID not set"
    ]


def test_api_failure_is_logged_never_raised_never_leaks_token(db, add, tg, caplog):
    profile(db, "first")
    profile(db, "second")
    transport, sent = tg(status=500)
    with caplog.at_level(logging.DEBUG):  # httpx logs request URLs at INFO
        run(db, [add()], transport)  # does not raise
    assert len(sent) == 2  # the first failure does not stop the second message
    assert "Telegram message for first failed: HTTPStatusError" in caplog.text
    assert "second failed" not in caplog.text
    assert "abc" not in caplog.text


def test_invalid_profile_is_skipped(db, add, tg):
    profile(db, "bad", max_age_days=0)
    profile(db, "all")
    transport, sent = tg()
    run(db, [add()], transport)
    assert [str(m["text"]).split(":")[0] for m in sent] == ["Job Watcher · all"]


def test_off_in_e2e_mode(db, add, tg, monkeypatch, caplog):
    monkeypatch.setattr(settings, "app_env", "e2e")
    monkeypatch.setattr(notifier, "_logged_off", False)
    assert not notifier.configured()
    transport, sent = tg()
    with caplog.at_level(logging.INFO, "app.services.notifier"):
        run(db, [add()], transport)
    assert sent == []
    assert "Telegram notifications off: e2e mode" in caplog.text


def test_messages_are_paced(db, add, tg, monkeypatch):
    gaps: list[float] = []

    async def sleep(s: float) -> None:
        gaps.append(s)

    monkeypatch.setattr(notifier, "SEND_GAP", 1.0)
    monkeypatch.setattr(notifier.asyncio, "sleep", sleep)
    profile(db, "a")
    profile(db, "b")
    transport, sent = tg()
    run(db, [add()], transport)
    assert len(sent) == 2 and gaps == [1.0]


def test_building_messages_failure_is_logged(db, add, tg, monkeypatch, caplog):
    def boom(*_: object) -> None:
        raise RuntimeError("x")

    monkeypatch.setattr(notifier, "_messages", boom)
    transport, sent = tg()
    with caplog.at_level(logging.ERROR, "app.services.notifier"):
        run(db, [add()], transport)
    assert sent == [] and "building the messages failed" in caplog.text
