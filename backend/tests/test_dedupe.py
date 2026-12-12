from app.services.dedupe import dedupe_key


def test_normalizes_case_punctuation_and_legal_suffix():
    assert dedupe_key("Acme, LLC", "Senior  Python-Developer") == dedupe_key(
        "acme", "senior python developer"
    )


def test_keeps_cyrillic_and_distinguishes_titles():
    assert dedupe_key("ТОВ Ромашка", "Розробник Python") == "ромашка|розробник python"
    assert dedupe_key("Acme", "Senior Dev") != dedupe_key("Acme", "Junior Dev")


def test_real_cross_source_duplicate_in_fixtures():
    """Agroplace posts the same job on DOU ("Agroplace") and Djinni ("Agroplace LTD")."""
    import json

    from tests.scrapers.golden import FIXTURES

    def key(src: str, ext_id: str) -> str:
        rows = json.loads((FIXTURES / src / "expected.json").read_text("utf-8"))
        r = next(r for r in rows if r["external_id"] == ext_id)
        return dedupe_key(r["company"], r["title"])

    assert key("dou", "382385") == key("djinni", "857603")
    assert key("djinni", "857603") != key("djinni", "857600")
