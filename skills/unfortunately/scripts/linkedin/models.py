"""Normalized data models for LinkedIn messages, applications, and cross-channel dedup."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        for fmt in (
            "%Y-%m-%d %H:%M:%S UTC",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
            "%m/%d/%y, %I:%M %p",
            "%m/%d/%Y, %I:%M %p",
            "%b %d, %Y",
            "%d %b %Y",
        ):
            try:
                dt = datetime.strptime(value.strip(), fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class LinkedInMessage:
    id: str
    thread_id: str
    sent_at: str
    sender_name: str
    sender_url: str = ""
    sender_headline: str = ""
    sender_company: str = ""
    is_from_me: bool = False
    subject: str = ""
    body: str = ""
    is_inmail: bool = False
    folder: str = "INBOX"
    source: str = "browser"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LinkedInMessage:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class LinkedInThread:
    thread_id: str
    participants: list[str] = field(default_factory=list)
    company: str = ""
    recruiter_name: str = ""
    recruiter_headline: str = ""
    job_title: str = ""
    first_message_at: str = ""
    last_message_at: str = ""
    is_inmail: bool = False
    is_job_related: bool = False
    is_recruiter_outreach: bool = False
    has_user_reply: bool = False
    user_ghosted_recruiter: bool = False
    recruiter_ghosted_user: bool = False
    event_type: str = "other"
    messages: list[LinkedInMessage] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["messages"] = [m.to_dict() for m in self.messages]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LinkedInThread:
        msgs = [LinkedInMessage.from_dict(m) for m in data.get("messages", [])]
        kwargs = {k: v for k, v in data.items() if k in cls.__dataclass_fields__ and k != "messages"}
        return cls(messages=msgs, **kwargs)


@dataclass
class LinkedInApplication:
    id: str
    applied_at: str
    company: str
    job_title: str
    job_url: str = ""
    location: str = ""
    is_easy_apply: bool = False
    status: str = "applied"
    status_text: str = ""
    source: str = "browser"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LinkedInApplication:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class EmailEvent:
    """Normalized email item used for cross-channel deduplication against LinkedIn."""

    id: str
    sent_at: str
    sender_email: str
    sender_name: str = ""
    subject: str = ""
    body: str = ""
    company: str = ""
    job_title: str = ""
    event_type: str = "other"
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EmailEvent:
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        if "raw" not in known:
            known["raw"] = dict(data)
        return cls(**known)


@dataclass
class LinkedInCollection:
    collected_at: str
    period_start: str
    period_end: str
    profile_name: str = ""
    source: str = "browser"
    schema_version: int = 1
    threads: list[LinkedInThread] = field(default_factory=list)
    applications: list[LinkedInApplication] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "collected_at": self.collected_at,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "profile_name": self.profile_name,
            "source": self.source,
            "summary": self.summary,
            "threads": [t.to_dict() for t in self.threads],
            "applications": [a.to_dict() for a in self.applications],
        }

    def save(self, path: Path | str) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n"
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=target.parent,
                prefix=f".{target.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = Path(tmp.name)
                tmp.write(payload)
            os.replace(tmp_path, target)
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
        return target

    @classmethod
    def load(cls, path: Path | str) -> LinkedInCollection:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            schema_version=data.get("schema_version", 1),
            collected_at=data.get("collected_at", utc_now_iso()),
            period_start=data.get("period_start", ""),
            period_end=data.get("period_end", ""),
            profile_name=data.get("profile_name", ""),
            source=data.get("source", "browser"),
            summary=data.get("summary", {}),
            threads=[LinkedInThread.from_dict(t) for t in data.get("threads", [])],
            applications=[LinkedInApplication.from_dict(a) for a in data.get("applications", [])],
        )
