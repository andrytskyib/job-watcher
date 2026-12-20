"""Third-party text made safe for a terminal, a log or a chat message."""

import unicodedata

_UNSAFE = {"Cc", "Cf", "Cs", "Zl", "Zp"}  # controls, format (bidi), surrogates, line seps


def safe_line(s: str | None) -> str:
    """Third-party text for a terminal or log: control/format chars (ESC, CR/LF, bidi) -> space,
    whitespace collapsed to one line."""
    return " ".join(
        "".join(" " if unicodedata.category(c) in _UNSAFE else c for c in s or "").split()
    )
