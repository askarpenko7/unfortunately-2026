"""Pure-stdlib ingestion for LinkedIn threads and applications collected via the built-in browser.

Accepts raw JSON captured by the agent's built-in browser pane:
  {
    "profile_name": "Sam",
    "threads": [
      {
        "thread_id": "...",
        "recruiter_name": "Anna HR",
        "recruiter_headline": "Recruiter at Acme",
        "is_inmail": true,
        "messages": [
          {"sender_name": "Anna HR", "sent_at": "...", "date_heading": "Apr 10", "subject": "...", "body": "..."}
        ]
      }
    ],
    "applications": [
      {"company": "Acme", "job_title": "Engineer", "applied_text": "Applied 2mo ago", "status_text": "Application viewed", "is_easy_apply": true}
    ]
  }
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from .models import (
    LinkedInApplication,
    LinkedInCollection,
    LinkedInMessage,
    LinkedInThread,
    format_iso_utc,
    parse_iso_datetime,
    utc_now_iso,
)

MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
    "янв": 1, "января": 1, "январь": 1,
    "фев": 2, "февр": 2, "февраля": 2, "февраль": 2,
    "мар": 3, "марта": 3, "март": 3,
    "апр": 4, "апреля": 4, "апрель": 4,
    "мая": 5, "май": 5,
    "июн": 6, "июня": 6, "июнь": 6,
    "июл": 7, "июля": 7, "июль": 7,
    "авг": 8, "августа": 8, "август": 8,
    "сен": 9, "сент": 9, "сентября": 9, "сентябрь": 9,
    "окт": 10, "октября": 10, "октябрь": 10,
    "ноя": 11, "нояб": 11, "ноября": 11, "ноябрь": 11,
    "дек": 12, "декабря": 12, "декабрь": 12,
}


def parse_linkedin_fuzzy_date(text: str, now: datetime | None = None) -> datetime | None:
    """Parse ISO, relative, or short LinkedIn UI dates (EN/RU) into UTC datetime."""
    if not text:
        return None
    now = now or datetime.now(timezone.utc)
    iso = parse_iso_datetime(text)
    if iso:
        return iso

    cleaned = re.sub(r"\s+", " ", text.strip()).lower()
    if not cleaned:
        return None

    if cleaned in {"today", "сегодня", "just now", "только что", "now", "сейчас"}:
        return now
    if cleaned in {"yesterday", "вчера"}:
        return now - timedelta(days=1)

    if re.fullmatch(r"\d{1,2}:\d{2}(\s*[ap]m)?", cleaned):
        return now

    rel = re.search(
        r"(\d+)\s*(min|mins|minute|minutes|m|h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks|"
        r"mo|mos|month|months|y|yr|yrs|year|years|"
        r"мин|ч|час|часа|часов|д|дн|день|дня|дней|нед|неделю|недели|недель|"
        r"мес|месяц|месяца|месяцев|г|год|года|лет)\b",
        cleaned,
    )
    if rel and any(tok in cleaned for tok in ("ago", "назад", "applied", "отклик", "viewed", "просмотр")):
        amount = int(rel.group(1))
        unit = rel.group(2)
        if unit in {"min", "mins", "minute", "minutes", "m", "мин"}:
            return now - timedelta(minutes=amount)
        if unit in {"h", "hr", "hrs", "hour", "hours", "ч", "час", "часа", "часов"}:
            return now - timedelta(hours=amount)
        if unit in {"d", "day", "days", "д", "дн", "день", "дня", "дней"}:
            return now - timedelta(days=amount)
        if unit in {"w", "wk", "wks", "week", "weeks", "нед", "неделю", "недели", "недель"}:
            return now - timedelta(days=amount * 7)
        if unit in {"mo", "mos", "month", "months", "мес", "месяц", "месяца", "месяцев"}:
            return now - timedelta(days=amount * 30)
        if unit in {"y", "yr", "yrs", "year", "years", "г", "год", "года", "лет"}:
            return now - timedelta(days=amount * 365)

    m2 = re.search(r"\b(\d{1,2})\s+([a-zа-яё]+)\.?(?:\s+(\d{4})\b)?", cleaned)
    if m2 and m2.group(2) in MONTH_MAP:
        day = int(m2.group(1))
        month = MONTH_MAP[m2.group(2)]
        year = int(m2.group(3)) if m2.group(3) else now.year
        candidate = _safe_utc_date(year, month, day)
        if candidate and not m2.group(3) and candidate > now + timedelta(days=2):
            candidate = _safe_utc_date(year - 1, month, day)
        return candidate

    m1 = re.search(r"\b([a-zа-яё]+)\.?\s+(\d{1,2})\b(?:,?\s*(\d{4})\b)?", cleaned)
    if m1 and m1.group(1) in MONTH_MAP:
        month = MONTH_MAP[m1.group(1)]
        day = int(m1.group(2))
        year = int(m1.group(3)) if m1.group(3) else now.year
        candidate = _safe_utc_date(year, month, day)
        if candidate and not m1.group(3) and candidate > now + timedelta(days=2):
            candidate = _safe_utc_date(year - 1, month, day)
        return candidate

    weekdays = {
        "monday": 0, "mon": 0, "понедельник": 0, "пн": 0,
        "tuesday": 1, "tue": 1, "вторник": 1, "вт": 1,
        "wednesday": 2, "wed": 2, "среда": 2, "ср": 2,
        "thursday": 3, "thu": 3, "четверг": 3, "чт": 3,
        "friday": 4, "fri": 4, "пятница": 4, "пт": 4,
        "saturday": 5, "sat": 5, "суббота": 5, "сб": 5,
        "sunday": 6, "sun": 6, "воскресенье": 6, "вс": 6,
    }
    for word, wd in weekdays.items():
        if re.fullmatch(word, cleaned):
            delta = (now.weekday() - wd) % 7 or 7
            return now - timedelta(days=delta)

    return None


def _safe_utc_date(year: int, month: int, day: int) -> datetime | None:
    try:
        return datetime(year, month, day, 12, 0, tzinfo=timezone.utc)
    except ValueError:
        return None


def _stable_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8", errors="ignore")).hexdigest()[:16]


def _normalize_app_status(status: str, status_text: str) -> str:
    if status in {"applied", "viewed", "resume_downloaded", "rejected", "in_progress", "offer"}:
        return status
    low = (status_text or status or "").lower()
    if any(k in low for k in ("not selected", "rejected", "no longer considering", "отклон")):
        return "rejected"
    if any(k in low for k in ("downloaded", "скачал")):
        return "resume_downloaded"
    if any(k in low for k in ("viewed", "просмотр")):
        return "viewed"
    return "applied"


def ingest_browser_json(
    source: Path | str | dict[str, Any],
    period_start: datetime,
    period_end: datetime,
    profile_name: str = "",
    now: datetime | None = None,
) -> LinkedInCollection:
    """Normalize raw LinkedIn JSON saved from the built-in browser into a LinkedInCollection."""
    now = now or datetime.now(timezone.utc)
    if isinstance(source, (str, Path)):
        raw = json.loads(Path(source).read_text(encoding="utf-8"))
    else:
        raw = source

    detected_name = (profile_name or str(raw.get("profile_name") or "")).strip()
    threads: list[LinkedInThread] = []

    for t_idx, raw_t in enumerate(raw.get("threads") or []):
        recruiter_name = str(raw_t.get("recruiter_name") or raw_t.get("title") or "").strip()
        recruiter_headline = str(raw_t.get("recruiter_headline") or raw_t.get("headline") or "").strip()
        thread_id = str(raw_t.get("thread_id") or "").strip() or _stable_id(recruiter_name, str(t_idx))
        thread_inmail = bool(raw_t.get("is_inmail"))

        messages: list[LinkedInMessage] = []
        for m_idx, raw_m in enumerate(raw_t.get("messages") or []):
            subject = str(raw_m.get("subject") or "").strip()
            body = str(raw_m.get("body") or raw_m.get("text") or "").strip()
            if not body and not subject:
                continue

            date_raw = str(
                raw_m.get("sent_at")
                or raw_m.get("date_heading")
                or raw_m.get("sent_at_raw")
                or raw_m.get("time_text")
                or raw_t.get("last_message_at")
                or ""
            ).strip()
            dt = parse_linkedin_fuzzy_date(date_raw, now=now)
            if dt and (dt < period_start or dt > period_end):
                continue

            sender = str(raw_m.get("sender_name") or raw_m.get("sender") or recruiter_name or "Unknown").strip()
            is_from_me = raw_m.get("is_from_me")
            if is_from_me is None:
                is_from_me = bool(detected_name and sender.lower() == detected_name.lower())
            is_inmail = bool(raw_m.get("is_inmail") or thread_inmail or subject)
            sent_at = format_iso_utc(dt) if dt else ""

            messages.append(
                LinkedInMessage(
                    id=str(raw_m.get("id") or _stable_id(thread_id, str(m_idx), sent_at, sender, body[:80])),
                    thread_id=thread_id,
                    sent_at=sent_at,
                    sender_name=sender,
                    sender_url=str(raw_m.get("sender_url") or ""),
                    sender_headline="" if is_from_me else (str(raw_m.get("sender_headline") or "") or recruiter_headline),
                    is_from_me=bool(is_from_me),
                    subject=subject,
                    body=body,
                    is_inmail=is_inmail,
                    source="browser",
                )
            )

        if not messages:
            continue
        messages.sort(key=lambda m: m.sent_at or "")
        participants = list(dict.fromkeys(
            p for p in [*(raw_t.get("participants") or []), *(m.sender_name for m in messages)]
            if p and p != "Unknown"
        ))
        if not recruiter_name:
            for p in participants:
                if not detected_name or p.lower() != detected_name.lower():
                    recruiter_name = p
                    break

        threads.append(
            LinkedInThread(
                thread_id=thread_id,
                participants=participants,
                company=str(raw_t.get("company") or "").strip(),
                recruiter_name=recruiter_name,
                recruiter_headline=recruiter_headline,
                job_title=str(raw_t.get("job_title") or "").strip(),
                first_message_at=messages[0].sent_at,
                last_message_at=messages[-1].sent_at,
                is_inmail=thread_inmail or any(m.is_inmail for m in messages),
                messages=messages,
            )
        )

    applications: list[LinkedInApplication] = []
    for a_idx, raw_a in enumerate(raw.get("applications") or []):
        company = str(raw_a.get("company") or "").strip()
        job_title = str(raw_a.get("job_title") or raw_a.get("title") or "").strip()
        if not company and not job_title:
            continue
        date_raw = str(raw_a.get("applied_at") or raw_a.get("applied_text") or "").strip()
        dt = parse_linkedin_fuzzy_date(date_raw, now=now)
        if dt and (dt < period_start or dt > period_end):
            continue
        status_text = str(raw_a.get("status_text") or "").strip()
        status = _normalize_app_status(str(raw_a.get("status") or ""), status_text)
        job_url = str(raw_a.get("job_url") or raw_a.get("href") or "").strip()
        applications.append(
            LinkedInApplication(
                id=str(raw_a.get("id") or _stable_id(job_url or company, job_title, str(a_idx))),
                applied_at=format_iso_utc(dt) if dt else "",
                company=company,
                job_title=job_title,
                job_url=job_url,
                location=str(raw_a.get("location") or "").strip(),
                is_easy_apply=bool(raw_a.get("is_easy_apply")),
                status=status,
                status_text=status_text,
                source="browser",
            )
        )

    threads.sort(key=lambda t: t.last_message_at or "", reverse=True)
    applications.sort(key=lambda a: a.applied_at or "", reverse=True)

    return LinkedInCollection(
        collected_at=utc_now_iso(),
        period_start=format_iso_utc(period_start),
        period_end=format_iso_utc(period_end),
        profile_name=detected_name,
        source="browser",
        threads=threads,
        applications=applications,
    )
