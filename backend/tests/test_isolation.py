"""Two users never see or change each other's state (ADR 0010 §5)."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Role, User, UserVacancyState, Vacancy
from app.services import notifier


@pytest.fixture
def bob(make_user: Callable[..., User], sign_in: Callable[[User], TestClient]) -> TestClient:
    return sign_in(make_user("bob@x.io", Role.user))


def items(c: TestClient, **params: object) -> dict[int, tuple[str, str]]:
    r = c.get("/api/vacancies", params=params)
    return {v["id"]: (v["status"], v["notes"]) for v in r.json()["items"]}


def test_vacancy_state_is_per_user(
    client: TestClient, bob: TestClient, add: Callable[..., Vacancy], db: Session
) -> None:
    a, b = add("A").id, add("B").id
    assert client.patch(f"/api/vacancies/{a}", json={"status": "hidden"}).status_code == 200
    body = {"status": "saved", "notes": "call"}
    assert client.patch(f"/api/vacancies/{b}", json=body).json()["notes"] == "call"

    assert items(client) == {b: ("saved", "call")}
    assert items(bob) == {a: ("new", ""), b: ("new", "")}
    assert items(bob, status=["new"]).keys() == {a, b}
    assert items(bob, status=["saved", "hidden"]) == {}
    assert items(client, status=["new"]) == {}
    detail = bob.get(f"/api/vacancies/{b}").json()
    assert (detail["status"], detail["notes"], detail["status_changed_at"]) == ("new", "", None)
    counts = [c.get("/api/vacancies/summary").json()["by_status"] for c in (client, bob)]
    assert [(c["new"], c["saved"], c["hidden"]) for c in counts] == [(0, 1, 1), (2, 0, 0)]

    bob.patch(f"/api/vacancies/{b}", json={"status": "rejected"})
    assert items(client) == {b: ("saved", "call")}
    assert items(bob)[b] == ("rejected", "")


def test_a_patch_without_changes_stores_nothing(
    client: TestClient, add: Callable[..., Vacancy], db: Session
) -> None:
    r = client.patch(f"/api/vacancies/{add().id}", json={})
    assert (r.status_code, r.json()["status"]) == (200, "new")
    assert db.scalar(select(func.count()).select_from(UserVacancyState)) == 0


def test_profiles_are_per_user(
    client: TestClient, bob: TestClient, add: Callable[..., Vacancy]
) -> None:
    strict = {"name": "strict", "profile": {"seniority": ["senior"]}}
    pid = client.post("/api/profiles", json=strict).json()["id"]
    client.patch(f"/api/profiles/{pid}", json={"is_active": True})
    v = add(seniority="junior").id

    assert bob.get("/api/profiles").json() == []
    assert bob.patch(f"/api/profiles/{pid}", json={"is_active": False}).status_code == 404
    assert bob.delete(f"/api/profiles/{pid}").status_code == 404
    # Nor does a's profile leak through the detail page: not as the active one, not by its id.
    d = bob.get(f"/api/vacancies/{v}").json()["decision"]
    assert d["visible"] and d["profile"] is None
    d = bob.get(f"/api/vacancies/{v}", params={"profile": pid}).json()["decision"]
    assert d["profile"] is None

    mine = bob.post("/api/profiles", json={"name": "mine"}).json()["id"]
    assert bob.patch(f"/api/profiles/{mine}", json={"is_active": True}).json()["is_active"]
    assert [p["is_active"] for p in client.get("/api/profiles").json()] == [True]


def test_profiles_notify_their_owners_chat(
    client: TestClient,
    bob: TestClient,
    user: User,
    add: Callable[..., Vacancy],
    db: Session,
) -> None:
    for c, name in ((client, "ann"), (bob, "bob")):
        c.post("/api/profiles", json={"name": name, "notify": True})
    v = add()
    status = "/api/profiles/telegram"
    assert client.put(status, json={"chat_id": 1}).json()["chat_id"] == 1
    assert bob.get(status).json()["chat_id"] is None
    assert [(c, name) for c, name, _ in notifier._messages(db, [v], None)] == [(1, "ann")]
    bob.put(status, json={"chat_id": 2})
    user.is_active = False
    db.commit()
    assert [(c, name) for c, name, _ in notifier._messages(db, [v], None)] == [(2, "bob")]
