"""Runs tests/filters/golden_cases.yaml: the executable spec of docs/FILTERS.md."""

from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.filters.engine import evaluate
from app.filters.profile import FilterName, FilterProfile, Verdict
from app.scrapers.base import VacancyDTO

TABLE = yaml.safe_load((Path(__file__).parent / "golden_cases.yaml").read_text("utf-8"))
CASES: list[dict[str, Any]] = TABLE["cases"]
EXPECTED_VALUES = {v.value for v in Verdict} | {"SKIPPED"}
# Only the engine's own filters; dedupe/repost/closed are covered by tests/e2e/.
MIN_CASES = 40


def merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def build(case: dict[str, Any]) -> tuple[FilterProfile, VacancyDTO]:
    d = TABLE["defaults"]
    profile = FilterProfile.model_validate(merge(d["profile"], case.get("profile", {})))
    vacancy = VacancyDTO.model_validate(merge(d["vacancy"], case.get("vacancy", {})))
    return profile, vacancy


# ---- table hygiene: these run now, before the engine exists ----


def test_table_size_and_unique_ids():
    ids = [c["id"] for c in CASES]
    assert len(ids) >= MIN_CASES
    assert [i for i, n in Counter(ids).items() if n > 1] == []


def test_every_filter_has_a_case():
    covered = {f for c in CASES for f in c.get("expected_reasons", {})}
    assert {f.value for f in FilterName} - covered == set()


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_case_is_well_formed(case):
    build(case)  # profile and vacancy validate against the real models
    # pydantic ignores unknown keys; a typo must not silently test nothing.
    assert set(case.get("vacancy", {})) <= set(VacancyDTO.model_fields)
    prof = case.get("profile", {})
    assert set(prof) <= set(FilterProfile.model_fields)
    for k, v in prof.items():
        if isinstance(v, dict):
            sub = FilterProfile.model_fields[k].annotation
            fields = next(a for a in getattr(sub, "__args__", (sub,)) if a is not type(None))
            assert set(v) <= set(fields.model_fields), (k, v)
    assert case["expected_result"] in {"kept", "dropped"}
    for f, v in case.get("expected_reasons", {}).items():
        assert f in FilterName.__members__ and v in EXPECTED_VALUES, (f, v)
    for f in case.get("expected_unverified", []):
        assert f in FilterName.__members__
    for f in case.get("reason_contains", {}):
        assert f in FilterName.__members__


# ---- the spec itself: xfail until the engine is implemented ----


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
@pytest.mark.xfail(raises=NotImplementedError, reason="filter engine not implemented yet")
def test_golden(case):
    profile, vacancy = build(case)
    # ponytail: first_seen_at isn't a DTO field; pass it via published_at fallback until the
    # engine takes a stored Vacancy. Revisit when evaluate() gets its final signature.
    if vacancy.published_at is None and "first_seen_at" in case:
        vacancy = vacancy.model_copy(update={"published_at": case["first_seen_at"]})
    decision = evaluate(profile, vacancy, rates=TABLE["rates"], now=TABLE["now"])

    by_filter = {r.filter.value: r for r in decision.results}
    assert decision.visible == (case["expected_result"] == "kept"), by_filter
    for f, want in case.get("expected_reasons", {}).items():
        got = by_filter.get(f)
        assert (got.verdict.value if got else "SKIPPED") == want, (f, got)
    if "expected_unverified" in case:
        assert sorted(decision.unverified) == sorted(case["expected_unverified"])
    for f, text in case.get("reason_contains", {}).items():
        assert text.lower() in by_filter[f].reason.lower()
    assert case.get("min_score", 0) <= decision.score <= case.get("max_score", 100)
    assert isinstance(TABLE["now"], datetime)
