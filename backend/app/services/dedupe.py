import re

_NON_WORD = re.compile(r"[\W_]+")
_LEGAL = re.compile(r"\b(llc|ltd|inc|gmbh|corp|тов|фоп)\b")


def _norm(s: str) -> str:
    s = _NON_WORD.sub(" ", s.casefold())
    return " ".join(_LEGAL.sub(" ", s).split())


def dedupe_key(company: str, title: str) -> str:
    return f"{_norm(company)}|{_norm(title)}"
