"""GET /api/vacancies evaluates against the working copy in the query params (ADR 0007).
Filter semantics live in the golden table; these tests pin the URL -> profile mapping, tabs,
counts, sorting and the retired params."""

from datetime import datetime, timedelta
from typing import Any

import pytest

from app.models import Status, utcnow

FULL = {"description_is_full": True}


def get(client, **params) -> dict[str, Any]:
    r = client.get("/api/vacancies", params={"page_size": 100, **params})
    assert r.status_code == 200, r.text
    return r.json()


def ids(client, **params) -> list[int]:
    return sorted(i["id"] for i in get(client, **params)["items"])


def tabs(client, **params) -> tuple[list[int], list[int]]:
    return ids(client, **params), ids(client, tab="filtered", **params)


# param -> (vacancy it keeps, vacancy it hides, vacancy with unknown data: kept + unverified)
CASES: list[tuple[str, dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any] | None]] = [
    ("categories", {"categories": ["frontend"]},
     {"title": "Angular Developer"}, {"title": "QA Engineer", "category": "QA"},
     {"title": "Developer"}),
    ("must", {"must": ["angular"]},
     {"description": "angular", **FULL}, {"description": "react only", **FULL},
     {"description": "react only"}),  # a snippet can't prove absence
    ("must_mode", {"must": ["angular", "rxjs"], "must_mode": "all"},
     {"description": "angular rxjs", **FULL}, {"description": "angular", **FULL}, None),
    ("exclude_kw", {"exclude_kw": ["gambling"]},
     {"description": "fintech"}, {"description": "a gambling platform"}, None),
    ("remote_ok", {"remote_ok": True, "hybrid_ok": False, "office_ok": False},
     {"work_format": "remote"}, {"work_format": "office", "location": "Kyiv"}, {}),
    ("locations", {"locations": ["Kyiv"]},
     {"work_format": "office", "location": "Kyiv"}, {"work_format": "office", "location": "Lviv"},
     {"work_format": "office"}),
    ("country", {"country": "Ukraine"},
     {"work_format": "remote"},
     {"work_format": "remote", "title": "Dev (Remote, US only)",
      "description": "Candidates must be located in the US."}, None),
    ("countries", {"country": ["Romania", "Ukraine"]},
     {"work_format": "office", "location": "Cluj-Napoca"},
     {"work_format": "office", "location": "Berlin"}, {"work_format": "office"}),
    ("seniority", {"seniority": ["senior"]},
     {"seniority": "senior"}, {"seniority": "junior"}, {"title": "Developer"}),
    ("employment_type", {"employment_type": ["full-time"]},
     {"employment_type": "full-time"}, {"employment_type": "part-time"}, {}),
    ("salary_min", {"salary_min": 3000},
     {"salary_min": 3500, "salary_currency": "USD"},
     {"salary_min": 1000, "salary_max": 1500, "salary_currency": "USD"}, {}),
    ("salary_period", {"salary_min": 3000},  # 40 USD/h = 6400/month: an hourly rate is not dropped
     {"salary_min": 40, "salary_currency": "USD", "salary_period": "hour"},
     {"salary_min": 10, "salary_currency": "USD", "salary_period": "hour"}, None),
    ("currency_period", {"salary_min": 20, "currency": "usd", "period": "hour"},
     {"salary_min": 4000, "salary_currency": "USD"},
     {"salary_min": 2000, "salary_currency": "USD"}, None),
    ("english", {"english": "B1"},
     {"english_level": "B1"}, {"english_level": "C1"}, {}),
    ("tz", {"tz": "Europe/Kyiv"},
     {"description": "At least 4 hours overlap with CET."},
     {"description": "You must work 9am-5pm PST."}, None),
    ("blacklist", {"blacklist": ["Evil Corp"]},
     {"company": "Good Co"}, {"company": "Evil Corp LLC"}, None),
    ("domains", {"domains": ["crypto"]},
     {"industry": "fintech"}, {"industry": "crypto"}, None),
    ("agency", {"agency": "hide"},
     {"company": "Product Co"},
     {"company": "GoodWill HR", "description": "Our client, a product company, is hiring."}, None),
    ("relocation", {"relocation": "hide"},
     {"description": "Remote."},
     {"description": "Relocation to Warsaw is required within 3 months."}, None),
    ("days", {"days": 3},  # SQL narrowing: older rows are in neither tab
     {}, {"published_at": utcnow() - timedelta(days=5)}, None),
]  # fmt: skip


UNKNOWN_FILTER = {
    "categories": "category", "must": "must_have", "remote_ok": "work_format",
    "locations": "work_format", "countries": "work_format", "seniority": "seniority",
    "employment_type": "employment_type",
    "salary_min": "salary", "english": "english",
}  # fmt: skip


@pytest.mark.parametrize(
    ("name", "params", "keep", "hide", "unknown"), CASES, ids=[c[0] for c in CASES]
)
def test_each_profile_param_hides_only_a_mismatch(client, add, name, params, keep, hide, unknown):
    def row(n: str, kw: dict[str, Any]):
        kw = {"company": f"{name}-{n}", **kw}
        return add(kw.pop("title", "Engineer"), kw.pop("company"), **kw)

    k, h = row("keep", keep), row("hide", hide)
    u = row("unknown", unknown) if unknown is not None else None
    matches, filtered = tabs(client, **params)
    assert matches == sorted([k.id] + ([u.id] if u else []))
    assert filtered == ([] if name == "days" else [h.id])
    if u:
        item = next(i for i in get(client, **params)["items"] if i["id"] == u.id)
        assert UNKNOWN_FILTER[name] in item["unverified"], item


def test_no_params_hides_only_miltech(client, add):
    a, b = add("A", "A"), add("B", "B", work_format="office")
    army = add("C", "Азов, 1 корпус НГУ")
    assert tabs(client) == ([a.id, b.id], [army.id])
    assert tabs(client, miltech="show") == ([a.id, b.id, army.id], [])


def test_soft_params_only_change_the_score(client, add):
    plain = add("Dev", "Plain Co")
    nice = add("Dev", "Nice Co", description="rxjs")
    white = add("Dev", "Good Co")
    params = {"nice": ["rxjs"], "whitelist": ["Good Co"], "agency": "penalize"}
    agency = add("Dev", "GoodWill HR", description="Our client, a product company, is hiring.")
    items = {i["id"]: i["score"] for i in get(client, **params)["items"]}
    assert set(items) == {plain.id, nice.id, white.id, agency.id}
    assert items[nice.id] > items[plain.id] and items[white.id] > items[plain.id]
    assert items[agency.id] < items[plain.id]


def test_item_carries_reasons_and_filtered_tab_carries_mismatch_reasons(client, add):
    add("Angular Developer", "Ok Co", description="angular", **FULL)
    add("QA", "Bad Co", description="gambling")
    params = {"must": ["angular"], "exclude_kw": ["gambling"]}
    m = get(client, **params)["items"][0]
    assert m["score"] is not None and m["match_reasons"] and m["mismatch_reasons"] == []
    f = get(client, tab="filtered", **params)["items"][0]
    assert f["score"] is None
    assert any("gambling" in r for r in f["mismatch_reasons"]), f


def test_non_usd_salary_carries_its_usd_value(client, add):
    add("A", "Euro", salary_min=3000, salary_max=4000, salary_currency="EUR")
    add("B", "Dollar", salary_min=3000, salary_currency="USD")
    add("C", "Odd", salary_min=3000, salary_currency="XYZ")
    items = {i["company"]: i for i in get(client)["items"]}
    assert (items["Euro"]["salary_usd_min"], items["Euro"]["salary_usd_max"]) == (3240, 4320)
    for c in ("Dollar", "Odd"):
        assert items[c]["salary_usd_min"] is None


def test_counts_and_status(client, add):
    keep = add("A", "A")
    hidden_by_me = add("B", "B", status=Status.hidden)
    saved = add("C", "C", status=Status.saved, description="gambling")
    dropped_and_hidden = add("D", "D", status=Status.hidden, description="gambling")
    p = {"exclude_kw": ["gambling"]}
    r = get(client, **p)
    assert [i["id"] for i in r["items"]] == [keep.id]
    # filtered ignores the default "all but hidden" exclusion
    assert r["counts"] == {"matches": 1, "filtered": 2} and r["total"] == 1
    assert ids(client, tab="filtered", **p) == [saved.id, dropped_and_hidden.id]
    r = get(client, status=["hidden"], **p)
    assert [i["id"] for i in r["items"]] == [hidden_by_me.id]
    assert r["counts"] == {"matches": 1, "filtered": 1}


def test_view_params_narrow_both_tabs(client, add):
    a = add("Python Dev", "A", source="djinni", description="FastAPI")
    add("Розробник Python", "B")
    assert ids(client, q="fastapi") == [a.id]
    # Cyrillic case-insensitive: builtin C.UTF-8 locale (ADR 0011 §4)
    assert len(ids(client, q="РОЗРОБНИК")) == 1
    assert ids(client, sources=["djinni"]) == [a.id]
    assert client.get("/api/vacancies", params={"sources": ["nope"]}).status_code == 422


def test_score_is_the_default_sort_with_date_then_id_ties(client, add):
    now = utcnow()
    old = add("Dev", "Old", published_at=now - timedelta(days=3), description="rxjs")
    new = add("Dev", "New", published_at=now - timedelta(days=1))
    tie_a = add("Dev", "TieA", published_at=now - timedelta(days=1))
    order = [i["id"] for i in get(client, nice=["rxjs"])["items"]]
    assert order[0] == old.id  # nice-to-have hit outweighs freshness
    assert order[1:] == [tie_a.id, new.id]  # same score and date: -id
    assert [i["id"] for i in get(client, sort="-date")["items"]] == [tie_a.id, new.id, old.id]
    assert [i["id"] for i in get(client, sort="date")["items"]] == [old.id, tie_a.id, new.id]


def test_filtered_tab_sorts_by_date_even_when_score_is_asked(client, add):
    now = utcnow()
    a = add("Dev", "A", published_at=now - timedelta(days=2), description="gambling")
    b = add("Dev", "B", published_at=now - timedelta(days=1), description="gambling")
    for sort in (None, "-score"):
        params = {"tab": "filtered", "exclude_kw": ["gambling"], **({"sort": sort} if sort else {})}
        assert [i["id"] for i in get(client, **params)["items"]] == [b.id, a.id]


def test_salary_sort_and_pagination(client, add):
    vs = [add(f"V{i}", company=f"C{i}", salary_max=i * 1000) for i in range(1, 5)]
    none = add("N", "N")
    r = get(client, sort="-salary", page=2, page_size=2)
    assert r["total"] == 5
    assert [i["id"] for i in r["items"]] == [vs[1].id, vs[0].id]
    asc = [i["id"] for i in get(client, sort="salary")["items"]]
    assert asc == [v.id for v in vs] + [none.id]  # nulls last


def test_salary_sort_reads_the_period(client, add):
    monthly = add("M", "M", salary_min=1000)
    hourly = add("H", "H", salary_min=40, salary_period="hour")  # 6400 / month
    assert [i["id"] for i in get(client, sort="-salary")["items"]] == [hourly.id, monthly.id]


def test_blank_keywords_are_ignored(client, add):
    v = add("Dev", "A", description="react", **FULL)
    assert tabs(client, must=[""], include=[" "], exclude_kw=[""]) == ([v.id], [])


def test_duplicates_grouped_per_tab(client, add):
    a = add("Python Dev", "Acme", source="dou")
    b = add("python  dev", "ACME LLC", source="djinni")
    items = get(client)["items"]
    assert [i["id"] for i in items] == [a.id]
    assert [d["id"] for d in items[0]["duplicates"]] == [b.id]
    assert ids(client, show_duplicates=True) == [a.id, b.id]
    # a hidden representative does not hide its visible duplicate
    a.description = "gambling"
    assert tabs(client, exclude_kw=["gambling"]) == ([b.id], [a.id])


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ({"include": ["fastapi", "django"]}, {"must": ["fastapi", "django"], "must_mode": "any"}),
        ({"exclude": ["gambling"]}, {"exclude_kw": ["gambling"]}),
        ({"exclude_companies": ["Evil Corp"]}, {"blacklist": ["Evil Corp"]}),
        ({"location": "Kyiv"}, {"locations": ["Kyiv"]}),
        ({"remote": True}, {"remote_ok": True, "hybrid_ok": False, "office_ok": False}),
        ({"remote": False}, {}),
    ],
    ids=["include", "exclude", "exclude_companies", "location", "remote", "remote_false"],
)
def test_retired_params_map_to_profile_params(client, add, old, new):
    add("Dev", "Evil Corp", description="gambling django", **FULL)
    add("Dev", "B", description="fastapi", work_format="office", location="Kyiv", **FULL)
    add("Dev", "C", work_format="remote", **FULL)
    add("Dev", "D", work_format="hybrid", location="Lviv", **FULL)
    add("Dev", "E")  # unknown format: kept by remote=true, with "unverified"
    assert tabs(client, **old) == tabs(client, **new)


def test_retired_remote_keeps_unknown_format(client, add):
    remote, _office, unknown = (
        add("R", "R", work_format="remote"),
        add("O", "O", work_format="office"),
        add("U", "U"),
    )
    assert ids(client, remote=True) == [remote.id, unknown.id]


def test_unconfigured_flags_default_to_true_when_work_format_is_set(client, add):
    office = add("O", "O", work_format="office", location="Kyiv")
    hybrid = add("H", "H", work_format="hybrid", location="Kyiv")
    assert tabs(client, hybrid_ok=False) == ([office.id], [hybrid.id])


def test_cache_follows_last_seen_at(client, add, db):
    v = add("Dev", "A")
    p = {"exclude_kw": ["gambling"]}
    assert tabs(client, **p) == ([v.id], [])
    v.description = "gambling"
    db.commit()
    assert tabs(client, **p) == ([v.id], [])  # same row version: cached decision
    v.last_seen_at = utcnow() + timedelta(seconds=1)  # what the pipeline does on rewrite
    db.commit()
    assert tabs(client, **p) == ([], [v.id])


def test_salary_max_and_profile_are_accepted_and_hide_nothing(client, add):
    v = add("Dev", "A", salary_min=3500, salary_currency="USD")
    above = add("Lead", "B", salary_min=6000, salary_currency="USD")  # max is no upper bound
    assert tabs(client, salary_min=3000, salary_max=5000, profile=7) == ([v.id, above.id], [])
    assert client.get("/api/vacancies", params={"salary_max": 10**8}).status_code == 422


def test_invalid_params_are_422(client):
    for bad in ({"must_mode": "some"}, {"english": "Z9"}, {"work_from": 25}, {"tab": "x"},
                {"categories": ["cobol"]}, {"salary_min": -1}, {"relocation": "yes"},
                {"must": ["k"] * 51}, {"nice": ["x" * 101]}, {"q": "x" * 201},
                {"days": 999_999_999}):  # fmt: skip
        assert client.get("/api/vacancies", params=bad).status_code == 422, bad


def test_patch(client, add):
    v = add()
    r = client.patch(f"/api/vacancies/{v.id}", json={"status": "applied", "notes": "sent CV"})
    assert r.json()["status"] == "applied" and r.json()["notes"] == "sent CV"
    assert client.patch("/api/vacancies/999", json={"status": "saved"}).status_code == 404
    assert client.patch(f"/api/vacancies/{v.id}", json={"status": "bogus"}).status_code == 422


def test_status_change_records_its_time(client, add, monkeypatch):
    v = add()
    assert client.get(f"/api/vacancies/{v.id}").json()["status_changed_at"] is None  # never guessed
    t1 = datetime(2026, 3, 1, 10, 0)
    monkeypatch.setattr("app.api.vacancies.utcnow", lambda: t1)

    def patch(body: dict[str, str]) -> dict[str, object]:
        return client.patch(f"/api/vacancies/{v.id}", json=body).json()

    assert patch({"notes": "x"})["status_changed_at"] is None  # notes only: no status change
    assert patch({"status": "saved"})["status_changed_at"] == "2026-03-01T10:00:00"
    monkeypatch.setattr("app.api.vacancies.utcnow", lambda: t1 + timedelta(days=1))
    assert patch({"status": "saved"})["status_changed_at"] == "2026-03-01T10:00:00"  # same column
    assert patch({"status": "applied"})["status_changed_at"] == "2026-03-02T10:00:00"


def test_work_hours_and_overlap_reach_the_timezone_filter(client, add):
    pst = add("Dev", "A", description="You must work 9am-5pm PST.")  # 19-03 Kyiv
    assert tabs(client, tz="Europe/Kyiv") == ([], [pst.id])
    assert tabs(client, tz="Europe/Kyiv", work_from=18, work_to=24) == ([pst.id], [])
    assert tabs(client, tz="Europe/Kyiv", overlap=0) == ([pst.id], [])


def test_cache_keeps_the_last_profiles(client, add):
    from app.services import decision_cache

    add()
    size = decision_cache._CACHE_PROFILES
    for n in range(size):
        get(client, nice=[f"kw{n}"])
    first = next(iter(decision_cache._cache))
    get(client, nice=["kw0"])  # a hit moves kw0 to the end: kw1 is now the oldest
    assert next(reversed(decision_cache._cache)) == first
    get(client, nice=[f"kw{size}"])
    assert len(decision_cache._cache) == size and first in decision_cache._cache


# --- GET /api/vacancies/{id}: the decision trace (UI_DESIGN screen 3) ---


def detail(client, vid: int, **params) -> dict[str, Any]:
    r = client.get(f"/api/vacancies/{vid}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def saved(user, db):
    from app.models import FilterProfileRow

    def _saved(name: str, active: bool = False, **profile) -> int:
        p = FilterProfileRow(user_id=user.id, name=name, profile=profile, is_active=active)
        db.add(p)
        db.commit()
        return p.id

    return _saved


def test_detail_visible_for_the_active_profile(client, add, saved):
    saved("other", seniority=["junior"])
    saved("main", active=True, seniority=["senior"])
    v = add("Senior Dev", "A", seniority="senior", notes="call Monday")
    dupe = add("Senior Dev", "A", source="djinni", seniority="senior")
    body = detail(client, v.id)
    d = body["decision"]
    assert d["visible"] and d["profile"] == "main" and d["evaluated_at"]
    [r] = [x for x in d["results"] if x["filter"] != "miltech"]
    assert (r["filter"], r["verdict"], r["hard"]) == ("seniority", "MATCH", True) and r["reason"]
    assert body["score"] == d["score"] and body["notes"] == "call Monday"
    assert body["duplicates"] == [{"id": dupe.id, "source": "djinni", "url": "https://x"}]


def test_detail_hidden_by_url_params_named_after_the_base_profile(client, add, saved):
    pid = saved("main", active=True)
    v = add("Junior Dev", "A", seniority="junior")
    body = detail(client, v.id, seniority="senior", profile=pid)
    d = body["decision"]
    assert not d["visible"] and d["profile"] == "main" and body["score"] is None
    [r] = [x for x in d["results"] if x["filter"] != "miltech"]
    assert (r["filter"], r["verdict"], r["hard"]) == ("seniority", "MISMATCH", True)
    assert body["mismatch_reasons"] == [r["reason"]]
    assert detail(client, v.id, seniority="senior")["decision"]["profile"] is None


def test_detail_profile_id_alone_is_an_empty_working_copy_like_the_list(client, add, saved):
    saved("main", active=True, seniority=["senior"])
    pid = saved("strict", seniority=["senior"])
    v = add("Junior Dev", "A", seniority="junior")
    assert not detail(client, v.id)["decision"]["visible"]  # bare URL: the active profile
    d = detail(client, v.id, profile=pid)["decision"]  # e.g. after *Clear all filters*
    assert d["visible"] and d["profile"] == "strict" and tabs(client, profile=pid) == ([v.id], [])
    d = detail(client, v.id, profile=999, seniority="senior")["decision"]  # deleted base profile
    assert not d["visible"] and d["profile"] is None


def test_detail_without_profiles_hides_only_miltech(client, add):
    body = detail(client, add().id)
    d = body["decision"]
    assert d["visible"] and d["profile"] is None
    assert [r["filter"] for r in d["results"]] == ["miltech"] and body["match_reasons"] == []
    army = add("Dev", "Азов, 1 корпус НГУ")
    assert not detail(client, army.id)["decision"]["visible"]
    assert detail(client, army.id, miltech="show")["decision"]["visible"]


def test_detail_unknown_id_is_404(client, add):
    v = add()
    r = client.get("/api/vacancies/999")
    assert r.status_code == 404 and r.json() == {"detail": "Vacancy not found"}
    assert client.get(f"/api/vacancies/{v.id}", params={"english": "Z9"}).status_code == 422


def test_summary_counts_every_row_by_source_status_and_age(client, add):
    old = utcnow() - timedelta(hours=25)
    add("A", "A", source="djinni")
    add("B", "B", status=Status.saved, published_at=old)
    add("C", "C", status=Status.hidden, published_at=old, first_seen_at=utcnow())
    r = client.get("/api/vacancies/summary")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "by_source": {"djinni": 1, "dou": 2},
        "by_status": {
            "new": 1,
            "saved": 1,
            "applied": 0,
            "interview": 0,
            "rejected": 0,
            "hidden": 1,
        },
        "new_24h": 1,  # published_at wins over first_seen_at
    }


def test_summary_of_an_empty_db_has_every_status_at_zero(client):
    r = client.get("/api/vacancies/summary")
    assert r.status_code == 200, r.text
    assert r.json() == {"by_source": {}, "by_status": {s: 0 for s in Status}, "new_24h": 0}


def test_notes_are_bounded(client, add):
    v = add()
    long = {"notes": "x" * 10_001}
    assert client.patch(f"/api/vacancies/{v.id}", json=long).status_code == 422
    ok = {"notes": "x" * 9_999 + "\n"}
    assert client.patch(f"/api/vacancies/{v.id}", json=ok).json()["notes"] == ok["notes"]


NUL = "a\x00b"


def test_nul_is_a_422_not_a_500(client, db, add, caplog):
    v = add()
    p = client.post("/api/profiles", json={"name": "p"}).json()["id"]
    for method, url, body in (
        ("PATCH", f"/api/vacancies/{v.id}", {"notes": NUL}),
        ("POST", "/api/profiles", {"name": NUL}),
        ("POST", "/api/profiles", {"name": "x", "profile": {"exclude_keywords": [NUL]}}),
        ("PATCH", f"/api/profiles/{p}", {"name": NUL}),
        ("GET", "/api/vacancies?q=a%00b", None),
    ):
        caplog.clear()
        r = client.request(method, url, json=body)
        db.rollback()  # as closing the request's own session does
        assert (r.status_code, r.json()) == (422, {"detail": "A value can't be stored"}), url
        assert f"{method} '{url.split('?')[0]}'" in caplog.text  # without the query
