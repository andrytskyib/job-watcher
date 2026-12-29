import pytest
from sqlalchemy import event, select, update
from sqlalchemy.orm import ORMExecuteState, Session

from app.models import FilterDecision, FilterProfileRow, User


def test_profiles_crud(client, db: Session):
    r = client.post(
        "/api/profiles",
        json={"name": "Angular remote", "profile": {"seniority": ["senior"], "name": "stale"}},
    )
    assert r.status_code == 201
    p = r.json()
    assert p["is_active"] is False and p["notify"] is False
    assert p["profile"]["seniority"] == ["senior"]
    assert p["profile"]["name"] == "Angular remote"  # row name wins over the JSON copy

    r = client.patch(f"/api/profiles/{p['id']}", json={"notify": True, "name": "Ng"})
    assert r.status_code == 200
    body = r.json()
    assert body["notify"] is True and body["profile"]["seniority"] == ["senior"]
    assert body["profile"]["notify"] is True and body["profile"]["name"] == "Ng"
    assert [x["name"] for x in client.get("/api/profiles").json()] == ["Ng"]

    assert client.delete(f"/api/profiles/{p['id']}").status_code == 204
    assert client.delete(f"/api/profiles/{p['id']}").status_code == 404
    assert client.patch(f"/api/profiles/{p['id']}", json={"notify": True}).status_code == 404
    assert client.get("/api/profiles").json() == []


@pytest.mark.parametrize(
    "body",
    [
        {"name": ""},
        {"name": "x" * 101},
        {"name": "x", "profile": {"seniority": ["guru"]}},
        {"name": "x", "profile": {"max_age_days": 0}},
        {"name": "x", "profile": {"salary": {"min": 10_000_001}}},
        {"name": "x", "profile": {"timezone": {"work_hours": [9, 25]}}},
    ],
)
def test_profile_validation(client, body):
    assert client.post("/api/profiles", json=body).status_code == 422


def test_patch_validation(client):
    pid = client.post("/api/profiles", json={"name": "a"}).json()["id"]
    assert client.patch(f"/api/profiles/{pid}", json={"name": ""}).status_code == 422
    bad = {"profile": {"categories": ["php"]}}
    assert client.patch(f"/api/profiles/{pid}", json=bad).status_code == 422


def test_single_active_profile(client, db: Session):
    a, b = (client.post("/api/profiles", json={"name": n}).json()["id"] for n in "ab")

    def active() -> list[int]:
        return list(db.scalars(select(FilterProfileRow.id).where(FilterProfileRow.is_active)))

    assert client.patch(f"/api/profiles/{a}", json={"is_active": True}).json()["is_active"]
    assert active() == [a]
    client.patch(f"/api/profiles/{b}", json={"is_active": True})
    assert active() == [b]
    assert [p["is_active"] for p in client.get("/api/profiles").json()] == [False, True]
    client.patch(f"/api/profiles/{b}", json={"is_active": False})
    assert active() == []


def test_deleting_a_profile_deletes_its_decisions(client, db: Session, add):
    pid, other = (client.post("/api/profiles", json={"name": n}).json()["id"] for n in "pq")
    v = add()
    for i in (pid, other):
        db.add(
            FilterDecision(vacancy_id=v.id, profile_id=i, visible=True, score=50, profile_version=1)
        )
    db.commit()
    assert client.delete(f"/api/profiles/{pid}").status_code == 204
    assert db.scalars(select(FilterDecision.profile_id)).all() == [other]


def test_profile_names_are_unique_per_user(user, client, db: Session):
    a = client.post("/api/profiles", json={"name": "a"}).json()["id"]
    b = client.post("/api/profiles", json={"name": "b"}).json()["id"]
    taken = {"detail": 'You already have a profile named "a"'}
    r = client.post("/api/profiles", json={"name": "a"})
    assert (r.status_code, r.json()) == (409, taken)
    r = client.patch(f"/api/profiles/{b}", json={"name": "a"})
    assert (r.status_code, r.json()) == (409, taken)
    assert client.patch(f"/api/profiles/{a}", json={"name": "a"}).status_code == 200  # its own
    someone = User(email="other@example.com", password_hash="x", role="user")
    db.add(someone)
    db.flush()
    db.add(FilterProfileRow(user_id=someone.id, name="theirs", profile={}))
    db.commit()
    assert client.patch(f"/api/profiles/{b}", json={"name": "theirs"}).status_code == 200


def test_saved_my_country_comes_back_as_a_list(user, client, db: Session):
    """Saved before #30. The stored JSON stays as it is until the next save."""
    old = {"work_format": {"remote_ok": True, "my_country": "Ukraine"}}
    db.add(FilterProfileRow(name="old", profile=old, user_id=user.id))
    db.commit()
    work_format = client.get("/api/profiles").json()[0]["profile"]["work_format"]
    assert work_format["my_countries"] == ["Ukraine"] and "my_country" not in work_format


def test_countries_are_capped(client):
    for countries, status in ((["Ukraine"] * 50, 201), (["Ukraine"] * 51, 422), (["x" * 201], 422)):
        body = {
            "name": f"n{len(countries)}",
            "profile": {"work_format": {"my_countries": countries}},
        }
        assert client.post("/api/profiles", json=body).status_code == status


def test_invalid_stored_profile_is_left_out_not_a_500(user, client, db: Session, caplog):
    db.add_all(
        [
            FilterProfileRow(user_id=user.id, name="bad", profile={"seniority": ["wizard"]}),
            FilterProfileRow(user_id=user.id, name="good", profile={}),
        ]
    )
    db.commit()
    r = client.get("/api/profiles")
    assert r.status_code == 200
    assert [p["name"] for p in r.json()] == ["good"]
    assert "is invalid" in caplog.text and "wizard" not in caplog.text  # rules are private


def test_patch_of_an_invalid_stored_profile_needs_a_full_profile(user, client, db: Session):
    bad = FilterProfileRow(user_id=user.id, name="bad", profile={"seniority": ["wizard"]})
    db.add(bad)
    db.commit()
    r = client.patch(f"/api/profiles/{bad.id}", json={"is_active": True})
    assert r.status_code == 422
    db.refresh(bad)
    assert bad.is_active is False  # nothing was saved
    r = client.patch(f"/api/profiles/{bad.id}", json={"profile": {"seniority": ["senior"]}})
    assert r.status_code == 200 and r.json()["profile"]["seniority"] == ["senior"]


def test_telegram_chat(client, monkeypatch):
    from pydantic import SecretStr

    from app.config import settings
    from app.services import notifier

    url = "/api/profiles/telegram"
    assert client.get(url).json() == {"configured": False, "bot_username": None, "chat_id": None}
    monkeypatch.setattr(settings, "telegram_bot_token", SecretStr("1:x"))
    monkeypatch.setattr(notifier, "_bot", ("jw_bot", 0.0))
    on = {"configured": True, "bot_username": "jw_bot", "chat_id": -1001234567890}
    assert client.put(url, json={"chat_id": -1001234567890}).json() == on
    assert client.get(url).json() == on
    for bad in ("42", 1.5, True, 0, 2**53, "@me"):
        assert client.put(url, json={"chat_id": bad}).status_code == 422, bad
    assert client.put(url, json={}).status_code == 422  # removing is explicit
    assert client.get(url).json() == on
    assert client.put(url, json={"chat_id": None}).json()["chat_id"] is None


def test_reactivating_wins_over_an_activation_that_just_finished(client, db: Session):
    a, b = (client.post("/api/profiles", json={"name": n}).json()["id"] for n in "ab")
    client.patch(f"/api/profiles/{a}", json={"is_active": True})
    db.expunge_all()  # the next request reads the rows itself, as with its own session

    waited: list[bool] = []

    def other_request(state: ORMExecuteState) -> None:
        """While this one waits for the lock, another request activates b."""
        if state.is_select and "FOR UPDATE" in str(state.statement):
            waited.append(True)
            for pid in (a, b):
                db.connection().execute(
                    update(FilterProfileRow)
                    .where(FilterProfileRow.id == pid)
                    .values(is_active=pid == b)
                )

    event.listen(db, "do_orm_execute", other_request)
    assert client.patch(f"/api/profiles/{a}", json={"is_active": True}).json()["is_active"]
    active = select(FilterProfileRow.id).where(FilterProfileRow.is_active)
    assert waited and db.scalars(active).all() == [a]


def test_profiles_per_user_are_capped(client, monkeypatch):
    monkeypatch.setattr("app.api.profiles.MAX_PROFILES", 2)
    codes = [client.post("/api/profiles", json={"name": n}).status_code for n in "abc"]
    assert codes == [201, 201, 409]
