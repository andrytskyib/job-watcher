"""Telegram notifications (#11, #27): after a run, one message per profile with `notify = true`
to its owner's chat, listing the run's new vacancies that profile shows. Off without
TELEGRAM_BOT_TOKEN; a failure is logged and never fails the run."""

import asyncio
import logging
import re
import time
from collections.abc import Sequence
from datetime import datetime

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.filters.engine import evaluate
from app.filters.profile import FilterProfile
from app.models import FilterProfileRow, User, Vacancy, utcnow
from app.services.decision_cache import row_dto
from app.text import safe_line

MAX_CHARS = 4096  # Telegram's sendMessage text limit
TIMEOUT = 10.0
SEND_GAP = 1.0  # seconds between messages

# httpx logs each request URL at INFO, and this URL holds the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

log = logging.getLogger(__name__)
_logged_off = False


def configured() -> bool:
    return bool(settings.telegram_bot_token)


API = "https://api.telegram.org/bot"
BOT_RETRY = 300.0  # seconds before asking again after a failure
_bot: tuple[str | None, float] = (None, float("-inf"))  # (username, when it was asked)


def bot_username(transport: httpx.BaseTransport | None = None) -> str | None:
    """From getMe, kept for the life of the process. None: not known (no bot, or no answer)."""
    global _bot
    name, asked = _bot
    token = settings.telegram_bot_token
    if name or not token or settings.app_env == "e2e" or time.monotonic() - asked < BOT_RETRY:
        return name
    _bot = (None, time.monotonic())  # first: calls that arrive meanwhile don't ask too
    try:
        with httpx.Client(transport=transport, timeout=5) as client:
            r = client.get(f"{API}{token.get_secret_value()}/getMe")
        r.raise_for_status()
        found = str(r.json()["result"]["username"])
        if re.fullmatch(r"\w{1,64}", found, re.ASCII):  # it goes into a URL
            name = found
            _bot = (name, time.monotonic())
    except Exception as exc:  # not str(exc): it carries the URL, and the URL holds the token
        log.error("Telegram getMe failed: %s", type(exc).__name__)
    return name


def message(profile: str, rows: Sequence[Vacancy]) -> str:
    """Plain text (no parse_mode: titles are untrusted), cut with "+N more" to fit MAX_CHARS."""
    head = f"Job Watcher · {safe_line(profile)}: {len(rows)} new"
    parts, size = [head], len(head)
    for i, v in enumerate(rows):
        item = f"{safe_line(v.title)} — {safe_line(v.company) or '?'}"
        if _web_url(v.url):  # Telegram links URL-like text even in plain text: http(s) only
            item += f"\n{safe_line(v.url)}"
        reserve = len(f"\n\n+{len(rows)} more") if i < len(rows) - 1 else 0
        if size + 2 + len(item) + reserve > MAX_CHARS:
            parts.append(f"+{len(rows) - i} more")
            break
        parts.append(item)
        size += 2 + len(item)
    return "\n\n".join(parts)


def _web_url(url: str) -> bool:
    try:
        return httpx.URL(url).scheme in ("http", "https")
    except httpx.InvalidURL:
        return False


async def notify(
    db: Session,
    new: Sequence[Vacancy],
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    seen_since: datetime | None = None,
) -> None:
    """Never raises: the run's results are already committed. One failed message never stops
    the others. A new row whose dedupe_key a profile already showed on an earlier row last seen
    at or after `seen_since` (the same job on another source, or a repost) is not news to it."""
    global _logged_off
    token = settings.telegram_bot_token
    if not new:
        return
    if settings.app_env == "e2e" or not token:
        if not _logged_off:
            why = "e2e mode" if settings.app_env == "e2e" else "TELEGRAM_BOT_TOKEN not set"
            log.info("Telegram notifications off: %s", why)
            _logged_off = True
        return
    try:
        texts = _messages(db, new, seen_since)
    except Exception:
        log.exception("Telegram notification: building the messages failed")
        return
    url = f"{API}{token.get_secret_value()}/sendMessage"
    async with httpx.AsyncClient(transport=transport, timeout=TIMEOUT) as client:
        for i, (chat_id, profile_id, text) in enumerate(texts):
            if i:
                await asyncio.sleep(SEND_GAP)  # Telegram: about 1 message per second per chat
            try:
                body = {"chat_id": chat_id, "text": text}
                r = await client.post(url, json=body | {"disable_web_page_preview": True})
                r.raise_for_status()
            except Exception as exc:
                # Not str(exc): httpx errors carry the request URL, and the URL holds the token.
                why = type(exc).__name__
                log.error("Telegram message for profile #%s failed: %s", profile_id, why)


def _messages(
    db: Session, new: Sequence[Vacancy], seen_since: datetime | None
) -> list[tuple[int, int, str]]:
    """(chat id, profile id, text)"""
    now = utcnow()
    out: list[tuple[int, int, str]] = []
    earlier: dict[str, list[Vacancy]] = {}  # dedupe_key -> rows from before this run
    if seen_since is not None:
        twins = select(Vacancy).where(
            Vacancy.dedupe_key.in_({v.dedupe_key for v in new}),
            Vacancy.id.not_in({v.id for v in new}),
            Vacancy.last_seen_at >= seen_since,
        )
        for o in db.scalars(twins):
            earlier.setdefault(o.dedupe_key, []).append(o)
    q = (
        select(FilterProfileRow, User.telegram_chat_id)
        .join(User, User.id == FilterProfileRow.user_id)
        .where(FilterProfileRow.notify, User.is_active)
        .order_by(User.id, FilterProfileRow.name)
    )
    for p, chat_id in db.execute(q):
        if chat_id is None:
            continue
        try:
            profile = FilterProfile.model_validate(p.profile)
        except ValidationError:
            log.error("filter profile #%s is invalid, not notified", p.id)
            continue

        def shows(v: Vacancy, profile: FilterProfile = profile) -> bool:
            if v.expires_at is not None and v.expires_at <= now:
                return False  # not in the list either
            dto = row_dto(v)
            return evaluate(
                profile, dto, rates=settings.rates, now=now, first_seen_at=v.first_seen_at
            ).visible

        shown: dict[str, Vacancy] = {}  # dedupe_key -> the first new row this profile shows
        for v in new:
            k = v.dedupe_key
            if k not in shown and not any(map(shows, earlier.get(k, []))) and shows(v):
                shown[k] = v
        if shown:
            out.append((chat_id, p.id, message(p.name, list(shown.values()))))
    return out
