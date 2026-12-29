"""A job past the expiry date its source states is gone (ADR 0005, decision 15): from the list, the
counts, the detail page, the duplicates and Telegram. One the user has touched stays."""

from datetime import timedelta

import pytest

from app.models import Status, utcnow
from app.services import notifier

HOUR = timedelta(hours=1)


@pytest.fixture
def past():
    return utcnow() - HOUR


def ids(client, **params):
    return {i["id"] for i in client.get("/api/vacancies", params=params).json()["items"]}


def test_only_a_stated_past_date_hides_a_job(client, add, past):
    gone = add("Gone", expires_at=past)
    unknown, later = add("Unknown"), add("Later", expires_at=utcnow() + HOUR)
    assert ids(client) == {unknown.id, later.id}
    assert ids(client, tab="filtered") == set()
    assert client.get(f"/api/vacancies/{gone.id}").status_code == 404
    summary = client.get("/api/vacancies/summary").json()
    assert (summary["by_source"], summary["by_status"]["new"]) == ({"dou": 2}, 2)
    assert summary["new_24h"] == 2


@pytest.mark.parametrize("touched", [{"status": Status.applied}, {"notes": "call Ann"}])
def test_a_job_the_user_touched_stays(client, add, past, touched):
    v = add(expires_at=past, **({"status": Status.new, "notes": ""} | touched))
    assert ids(client) == {v.id}
    assert client.get(f"/api/vacancies/{v.id}").status_code == 200
    assert client.get("/api/vacancies/summary").json()["by_source"] == {"dou": 1}


def test_an_untouched_state_row_does_not_keep_a_job(client, add, past):
    add(expires_at=past, status=Status.new, notes="")
    assert ids(client) == set()


def test_an_expired_twin_neither_stands_for_the_group_nor_is_linked(client, add, past):
    add(expires_at=past)  # the older row would represent the group
    live = add(source="djinni")
    (item,) = client.get("/api/vacancies").json()["items"]
    assert (item["id"], item["duplicates"]) == (live.id, [])
    assert client.get(f"/api/vacancies/{live.id}").json()["duplicates"] == []


def test_telegram_skips_an_expired_job_and_ignores_an_expired_twin(db, user, add, past):
    from app.models import FilterProfileRow

    user.telegram_chat_id = 42
    db.add(FilterProfileRow(user_id=user.id, name="all", notify=True, profile={"name": "all"}))
    add("Back", expires_at=past)
    new = [add("Back", source="djinni"), add("Gone", expires_at=past)]
    ((_, _, text),) = notifier._messages(db, new, utcnow() - timedelta(days=30))
    assert "Back" in text
    assert "Gone" not in text
