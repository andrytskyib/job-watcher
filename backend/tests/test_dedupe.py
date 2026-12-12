from app.services.dedupe import dedupe_key


def test_normalizes_case_punctuation_and_legal_suffix():
    assert dedupe_key("Acme, LLC", "Senior  Python-Developer") == dedupe_key(
        "acme", "senior python developer"
    )


def test_keeps_cyrillic_and_distinguishes_titles():
    assert dedupe_key("ТОВ Ромашка", "Розробник Python") == "ромашка|розробник python"
    assert dedupe_key("Acme", "Senior Dev") != dedupe_key("Acme", "Junior Dev")
