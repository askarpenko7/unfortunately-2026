"""Importer for official LinkedIn Data Export archives (.zip) or extracted folders/CSVs."""

from __future__ import annotations

import csv
from datetime import datetime
import hashlib
import io
from pathlib import Path
import zipfile

from .models import (
    LinkedInApplication,
    LinkedInCollection,
    LinkedInMessage,
    LinkedInThread,
    format_iso_utc,
    parse_iso_datetime,
    utc_now_iso,
)


def _stable_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8", errors="ignore")).hexdigest()[:16]


def _read_csv_rows(text: str) -> list[dict[str, str]]:
    stream = io.StringIO(text.lstrip("\ufeff"))
    reader = csv.DictReader(stream)
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def _infer_profile_name(rows: list[dict[str, str]], explicit_name: str = "") -> str:
    if explicit_name:
        return explicit_name
    counts: dict[str, int] = {}
    for row in rows:
        for col in ("FROM", "TO"):
            val = row.get(col, "").strip()
            if val and "," not in val and val.lower() not in {"linkedin member"}:
                counts[val] = counts.get(val, 0) + 1
    return max(counts.items(), key=lambda kv: kv[1])[0] if counts else ""


def _parse_messages_csv(
    rows: list[dict[str, str]],
    period_start: datetime,
    period_end: datetime,
    profile_name: str = "",
) -> tuple[str, list[LinkedInThread]]:
    detected_name = _infer_profile_name(rows, profile_name)
    grouped: dict[str, list[LinkedInMessage]] = {}
    participants_map: dict[str, list[str]] = {}

    for idx, row in enumerate(rows):
        dt = parse_iso_datetime(row.get("DATE", ""))
        if dt and (dt < period_start or dt > period_end):
            continue

        conv_id = row.get("CONVERSATION ID") or _stable_id(
            row.get("FROM", ""), row.get("TO", ""), row.get("SUBJECT", "")
        )
        sender = row.get("FROM", "") or "Unknown"
        recipient = row.get("TO", "")
        sender_url = row.get("SENDER PROFILE URL", "")
        subject = row.get("SUBJECT", "")
        body = row.get("CONTENT", "")
        folder = row.get("FOLDER", "INBOX") or "INBOX"

        if not body and not subject:
            continue

        is_from_me = bool(detected_name and sender.lower() == detected_name.lower())
        is_inmail = bool(subject) or "inmail" in folder.lower() or "sponsored" in folder.lower()
        sent_at = format_iso_utc(dt) if dt else ""

        msg = LinkedInMessage(
            id=_stable_id(conv_id, str(idx), sent_at, sender, body[:80]),
            thread_id=conv_id,
            sent_at=sent_at,
            sender_name=sender,
            sender_url=sender_url,
            is_from_me=is_from_me,
            subject=subject,
            body=body,
            is_inmail=is_inmail,
            folder=folder,
            source="export",
        )
        grouped.setdefault(conv_id, []).append(msg)

        parts = participants_map.setdefault(conv_id, [])
        for person in [sender, *(p.strip() for p in recipient.split(",") if p.strip())]:
            if person and person not in parts and person != "Unknown":
                parts.append(person)

    threads: list[LinkedInThread] = []
    for tid, msgs in grouped.items():
        msgs.sort(key=lambda m: m.sent_at or "")
        parts = participants_map.get(tid, [])
        recruiter_name = ""
        for p in parts:
            if not detected_name or p.lower() != detected_name.lower():
                recruiter_name = p
                break
        threads.append(
            LinkedInThread(
                thread_id=tid,
                participants=parts,
                recruiter_name=recruiter_name,
                first_message_at=msgs[0].sent_at if msgs else "",
                last_message_at=msgs[-1].sent_at if msgs else "",
                is_inmail=any(m.is_inmail for m in msgs),
                messages=msgs,
            )
        )
    threads.sort(key=lambda t: t.last_message_at or "", reverse=True)
    return detected_name, threads


def _parse_job_applications_csv(
    rows: list[dict[str, str]],
    period_start: datetime,
    period_end: datetime,
) -> list[LinkedInApplication]:
    apps: list[LinkedInApplication] = []
    for idx, row in enumerate(rows):
        dt = parse_iso_datetime(row.get("Application Date", ""))
        if dt and (dt < period_start or dt > period_end):
            continue
        company = row.get("Company Name", "")
        title = row.get("Job Title", "")
        url = row.get("Job Url", "")
        if not company and not title:
            continue
        apps.append(
            LinkedInApplication(
                id=_stable_id(url or company, title, str(idx)),
                applied_at=format_iso_utc(dt) if dt else "",
                company=company,
                job_title=title,
                job_url=url,
                is_easy_apply=True,
                status="applied",
                source="export",
            )
        )
    apps.sort(key=lambda a: a.applied_at or "", reverse=True)
    return apps


def import_linkedin_export(
    source_path: Path | str,
    period_start: datetime,
    period_end: datetime,
    profile_name: str = "",
) -> LinkedInCollection:
    """Import messages and job applications from a LinkedIn Data Export zip, directory, or CSV."""
    path = Path(source_path)
    if not path.exists():
        raise FileNotFoundError(f"LinkedIn export path not found: {path}")

    msg_rows: list[dict[str, str]] = []
    job_rows: list[dict[str, str]] = []

    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            for name in zf.namelist():
                lower = Path(name).name.lower()
                if lower == "messages.csv":
                    msg_rows.extend(_read_csv_rows(zf.read(name).decode("utf-8", errors="replace")))
                elif lower.startswith("job applications") and lower.endswith(".csv"):
                    job_rows.extend(_read_csv_rows(zf.read(name).decode("utf-8", errors="replace")))
    elif path.is_dir():
        for csv_file in path.rglob("*.csv"):
            lower = csv_file.name.lower()
            if lower == "messages.csv":
                msg_rows.extend(_read_csv_rows(csv_file.read_text(encoding="utf-8", errors="replace")))
            elif lower.startswith("job applications") and lower.endswith(".csv"):
                job_rows.extend(_read_csv_rows(csv_file.read_text(encoding="utf-8", errors="replace")))
        for zfile in path.rglob("*.zip"):
            with zipfile.ZipFile(zfile, "r") as zf:
                for name in zf.namelist():
                    lower = Path(name).name.lower()
                    if lower == "messages.csv":
                        msg_rows.extend(_read_csv_rows(zf.read(name).decode("utf-8", errors="replace")))
                    elif lower.startswith("job applications") and lower.endswith(".csv"):
                        job_rows.extend(_read_csv_rows(zf.read(name).decode("utf-8", errors="replace")))
    elif path.is_file() and path.suffix.lower() == ".csv":
        rows = _read_csv_rows(path.read_text(encoding="utf-8", errors="replace"))
        if rows and ("CONVERSATION ID" in rows[0] or "CONTENT" in rows[0]):
            msg_rows.extend(rows)
        elif rows and ("Company Name" in rows[0] or "Job Title" in rows[0]):
            job_rows.extend(rows)
        else:
            raise ValueError(f"Unknown LinkedIn CSV export format: {path}")
    else:
        raise ValueError(f"Expected .zip archive, folder, or .csv LinkedIn export: {path}")

    detected_name, threads = _parse_messages_csv(msg_rows, period_start, period_end, profile_name=profile_name)
    apps = _parse_job_applications_csv(job_rows, period_start, period_end)

    return LinkedInCollection(
        collected_at=utc_now_iso(),
        period_start=format_iso_utc(period_start),
        period_end=format_iso_utc(period_end),
        profile_name=detected_name,
        source="export",
        threads=threads,
        applications=apps,
    )
