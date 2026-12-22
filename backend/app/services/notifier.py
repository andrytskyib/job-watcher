"""Telegram notifications (#11): after a run, one message per profile with `notify = true`,
listing the run's new vacancies that profile shows. Off without TELEGRAM_BOT_TOKEN /
TELEGRAM_CHAT_ID; a failure is logged and never fails the run."""

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import first_admin
from app.config import settings
from app.filters.engine import evaluate
from app.filters.profile import FilterProfile
from app.models import FilterProfileRow, Vacancy, utcnow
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
    return bool(
        settings.app_env != "e2e" and settings.telegram_bot_token and settings.telegram_chat_id
    )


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
    if not configured() or token is None:
        if not _logged_off:
            why = (
                "e2e mode" if settings.app_env == "e2e" else "TELEGRAM_BOT_TOKEN / _CHAT_ID not set"
            )
            log.info("Telegram notifications off: %s", why)
            _logged_off = True
        return
    try:
        texts = _messages(db, new, seen_since)
    except Exception:
        log.exception("Telegram notification: building the messages failed")
        return
    url = f"https://api.telegram.org/bot{token.get_secret_value()}/sendMessage"
    async with httpx.AsyncClient(transport=transport, timeout=TIMEOUT) as client:
        for i, (name, text) in enumerate(texts):
            if i:
                await asyncio.sleep(SEND_GAP)  # Telegram: about 1 message per second per chat
            try:
                body = {"chat_id": settings.telegram_chat_id, "text": text}
                r = await client.post(url, json=body | {"disable_web_page_preview": True})
                r.raise_for_status()
            except Exception as exc:
                # Not str(exc): httpx errors carry the request URL, and the URL holds the token.
                log.error("Telegram message for %s failed: %s", safe_line(name), type(exc).__name__)


def _messages(
    db: Session, new: Sequence[Vacancy], seen_since: datetime | None
) -> list[tuple[str, str]]:
    now, out = utcnow(), []
    earlier: dict[str, list[Vacancy]] = {}  # dedupe_key -> rows from before this run
    if seen_since is not None:
        q = select(Vacancy).where(
            Vacancy.dedupe_key.in_({v.dedupe_key for v in new}),
            Vacancy.id.not_in({v.id for v in new}),
            Vacancy.last_seen_at >= seen_since,
        )
        for o in db.scalars(q):
            earlier.setdefault(o.dedupe_key, []).append(o)
    # TELEGRAM_CHAT_ID is one chat for the whole server: the first admin's. #27 gives each user
    # their own chat and loops over the users here.
    owner = first_admin(db)
    if owner is None or not owner.is_active:
        return []
    mine = select(FilterProfileRow).where(
        FilterProfileRow.notify, FilterProfileRow.user_id == owner.id
    )
    for p in db.scalars(mine):
        try:
            profile = FilterProfile.model_validate(p.profile)
        except ValidationError:
            log.error("filter profile %s (#%s) is invalid, not notified", safe_line(p.name), p.id)
            continue

        def shows(v: Vacancy, profile: FilterProfile = profile) -> bool:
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
            out.append((p.name, message(p.name, list(shown.values()))))
    return out
