from datetime import timedelta

from app.models import Status, utcnow


def ids(client, **params) -> list[int]:
    r = client.get("/api/vacancies", params=params)
    assert r.status_code == 200, r.text
    return sorted(i["id"] for i in r.json()["items"])


def test_text_include_exclude(client, add):
    a = add("Senior Python Developer", description="FastAPI")
    b = add("Розробник Python", company="B")
    c = add("Java Developer", company="C", description="some python too")
    assert ids(client, q="fastapi") == [a.id]
    assert ids(client, q="РОЗРОБНИК") == [b.id]  # Cyrillic case-insensitive on SQLite
    assert ids(client, include=["fastapi", "розробник"]) == [a.id, b.id]
    assert ids(client, q="python", exclude=["senior"]) == [b.id, c.id]


def test_structured_filters(client, add):
    a = add(
        "A",
        source="djinni",
        work_format="remote",
        salary_min=3000,
        salary_max=4000,
        seniority="senior",
        location="Kyiv",
    )
    b = add("B", salary_min=1000, published_at=utcnow() - timedelta(days=5), company="Evil Corp")
    add("C", status=Status.hidden)
    assert ids(client) == [a.id, b.id]  # hidden excluded by default
    assert len(ids(client, status=["hidden"])) == 1
    assert ids(client, sources=["djinni"]) == [a.id]
    assert client.get("/api/vacancies", params={"sources": ["nope"]}).status_code == 422
    assert ids(client, remote=True) == [a.id]
    assert ids(client, salary_min=2000) == [a.id]
    assert ids(client, seniority=["senior"]) == [a.id]
    assert ids(client, location="kyi") == [a.id]
    assert ids(client, days=3) == [a.id]
    assert ids(client, exclude_companies=["evil corp"]) == [a.id]


def test_remote_filter_uses_work_format(client, add):
    remote = add("R", company="R", work_format="remote")
    hybrid = add("H", company="H", work_format="hybrid")
    unknown = add("U", company="U")
    assert ids(client, remote=True) == [remote.id]  # as before; ADR 0001 rework pending
    assert ids(client, remote=False) == [hybrid.id, unknown.id]  # unknown is never dropped
    item = client.get("/api/vacancies", params={"remote": True}).json()["items"][0]
    assert item["work_format"] == "remote" and "is_remote" not in item
    assert item["provenance"] == {} and item["missed_runs"] == 0
    assert item["description_is_full"] is False and item["reposted_from"] is None


def test_duplicates_grouped(client, add):
    a = add("Python Dev", "Acme", source="dou")
    b = add("python  dev", "ACME LLC", source="djinni")
    items = client.get("/api/vacancies").json()["items"]
    assert [i["id"] for i in items] == [a.id]
    assert [d["id"] for d in items[0]["duplicates"]] == [b.id]
    assert ids(client, show_duplicates=True) == [a.id, b.id]


def test_pagination_and_sort(client, add):
    vs = [add(f"V{i}", company=f"C{i}", salary_max=i * 1000) for i in range(5)]
    r = client.get("/api/vacancies", params={"sort": "-salary", "page": 2, "page_size": 2}).json()
    assert r["total"] == 5
    assert [i["id"] for i in r["items"]] == [vs[2].id, vs[1].id]


def test_patch(client, add):
    v = add()
    r = client.patch(f"/api/vacancies/{v.id}", json={"status": "applied", "notes": "sent CV"})
    assert r.json()["status"] == "applied" and r.json()["notes"] == "sent CV"
    assert client.patch("/api/vacancies/999", json={"status": "saved"}).status_code == 404
    assert client.patch(f"/api/vacancies/{v.id}", json={"status": "bogus"}).status_code == 422
