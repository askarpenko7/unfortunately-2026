"""Cross-channel deduplication between Email letters and LinkedIn events.

Removes redundant emails that duplicate LinkedIn messages or applications based on
date proximity and context (sender, company, hiring stage, and message overlap).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from difflib import SequenceMatcher
import re
from typing import Any

from .classifier import INTERVIEW_RE, OFFER_RE, REJECTION_RE, extract_company_from_text, normalize_company_name
from .models import EmailEvent, LinkedInApplication, LinkedInCollection, LinkedInThread, parse_iso_datetime

LINKEDIN_MAIL_DOMAINS = (
    "@linkedin.com",
    "@e.linkedin.com",
    "@bounce.linkedin.com",
)

LINKEDIN_NOTIFY_SENDERS = {
    "messages-noreply@linkedin.com",
    "inmail-hit-reply@linkedin.com",
    "jobs-noreply@linkedin.com",
    "jobs-listings@linkedin.com",
    "jobalerts-noreply@linkedin.com",
    "notifications-noreply@linkedin.com",
}

APPLICATION_CONFIRM_RE = re.compile(
    r"(your\s+application\s+(?:to|was\s+sent)|thank\s+you\s+for\s+applying|we\s+received\s+your\s+application|"
    r"application\s+received|ваш\s+отклик\s+отправлен|спасибо\s+за\s+отклик|получили\s+ваш\s+отклик)",
    re.IGNORECASE,
)

WORD_RE = re.compile(r"[a-zа-яё0-9]{3,}", re.IGNORECASE)
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "you", "your", "from", "have", "are", "was", "were",
    "will", "would", "about", "hello", "dear", "best", "regards", "thanks", "thank", "linkedin",
    "привет", "здравствуйте", "добрый", "день", "спасибо", "вам", "ваш", "ваша", "для", "что", "как", "это",
}


@dataclass
class DedupMatch:
    email_id: str
    email_subject: str
    email_date: str
    linkedin_kind: str
    linkedin_id: str
    reason: str
    score: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DedupResult:
    kept_emails: list[EmailEvent]
    removed_emails: list[EmailEvent]
    matches: list[DedupMatch]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kept_email_count": len(self.kept_emails),
            "removed_email_count": len(self.removed_emails),
            "matches": [m.to_dict() for m in self.matches],
        }


def letter_dict_to_email_event(letter: dict[str, Any]) -> EmailEvent:
    """Adapt a `wrap.py` letters.json dict (`n`, `date`, `name`, `addr`, `subj`, `body`) into EmailEvent."""
    subj = str(letter.get("subj") or "")
    body = str(letter.get("body") or "")
    combined = f"{subj}\n{body}"

    if OFFER_RE.search(combined):
        event_type = "offer"
    elif REJECTION_RE.search(combined):
        event_type = "rejection"
    elif INTERVIEW_RE.search(combined):
        event_type = "interview"
    elif APPLICATION_CONFIRM_RE.search(combined):
        event_type = "application"
    else:
        event_type = "other"

    company = str(letter.get("company") or "")
    if not company:
        company = extract_company_from_text(str(letter.get("name") or ""), combined)
    if not company:
        # Try "Thank you for applying to <Role> at <Company>" or sender name
        m = re.search(r"\b(?:at|to|with|в)\s+([A-ZА-ЯЁ][A-Za-zА-Яа-яЁё0-9&.\- ]{1,36})", subj)
        if m:
            company = m.group(1).strip(" .,-|")

    return EmailEvent(
        id=str(letter.get("n") or letter.get("id") or ""),
        sent_at=str(letter.get("date") or letter.get("sent_at") or ""),
        sender_email=str(letter.get("addr") or letter.get("sender_email") or "").lower(),
        sender_name=str(letter.get("name") or letter.get("sender_name") or ""),
        subject=subj,
        body=body,
        company=company,
        job_title=str(letter.get("job_title") or ""),
        event_type=event_type,
        raw=dict(letter),
    )


def _tokens(text: str) -> set[str]:
    if not text:
        return set()
    return {w.lower() for w in WORD_RE.findall(text) if w.lower() not in STOPWORDS}


def _text_similarity(a: str, b: str) -> float:
    a_clean = re.sub(r"\s+", " ", (a or "").lower()).strip()
    b_clean = re.sub(r"\s+", " ", (b or "").lower()).strip()
    if not a_clean or not b_clean:
        return 0.0
    if len(a_clean) >= 24 and (a_clean in b_clean or b_clean in a_clean):
        return 0.95
    ta, tb = _tokens(a_clean), _tokens(b_clean)
    jaccard = len(ta & tb) / len(ta | tb) if (ta and tb) else 0.0
    seq = SequenceMatcher(None, a_clean[:400], b_clean[:400]).ratio()
    return max(jaccard, seq)


def _days_between(a: datetime | None, b: datetime | None) -> float | None:
    if a is None or b is None:
        return None
    return abs((a - b).total_seconds()) / 86400.0


def _is_linkedin_email(email: EmailEvent) -> bool:
    addr = (email.sender_email or "").lower().strip()
    return any(addr.endswith(dom) for dom in LINKEDIN_MAIL_DOMAINS) or addr in LINKEDIN_NOTIFY_SENDERS


def _names_match(a: str, b: str) -> bool:
    na = re.sub(r"[^a-zа-яё ]+", "", (a or "").lower()).strip()
    nb = re.sub(r"[^a-zа-яё ]+", "", (b or "").lower()).strip()
    if not na or not nb:
        return False
    if na == nb or (len(na) >= 5 and (na in nb or nb in na)):
        return True
    parts_a = set(na.split())
    parts_b = set(nb.split())
    return len(parts_a) >= 2 and parts_a == parts_b


def _email_matches_thread(
    email: EmailEvent,
    thread: LinkedInThread,
    max_days_context: int = 7,
    max_days_same_stage: int = 14,
) -> tuple[str, float] | None:
    email_dt = parse_iso_datetime(email.sent_at)
    email_text = f"{email.subject}\n{email.body}".strip()
    email_company = normalize_company_name(email.company)
    thread_company = normalize_company_name(thread.company)

    closest_days: float | None = None
    best_msg_sim = 0.0
    for msg in thread.messages:
        msg_dt = parse_iso_datetime(msg.sent_at)
        d = _days_between(email_dt, msg_dt)
        if d is not None and (closest_days is None or d < closest_days):
            closest_days = d
        sim = _text_similarity(email_text, f"{msg.subject}\n{msg.body}")
        if sim > best_msg_sim:
            best_msg_sim = sim

    if _is_linkedin_email(email):
        sender_match = _names_match(email.sender_name, thread.recruiter_name) or (
            thread.recruiter_name and thread.recruiter_name.lower() in email_text.lower()
        )
        if closest_days is not None and closest_days <= 3:
            if sender_match or best_msg_sim >= 0.35:
                return ("linkedin_message_notification", max(0.9, best_msg_sim))

    sender_match = _names_match(email.sender_name, thread.recruiter_name)
    if sender_match:
        if closest_days is not None and closest_days <= max_days_context:
            if best_msg_sim >= 0.30 or (email_company and thread_company and email_company == thread_company) or closest_days <= 2:
                return ("same_recruiter_and_date", max(0.85, best_msg_sim))
        elif closest_days is None and len((thread.recruiter_name or "").split()) >= 2:
            # LinkedIn thread lacked a parsed date, but full recruiter name matches exactly in same year
            return ("same_recruiter_full_name", 0.82)

    if best_msg_sim >= 0.62 and (closest_days is None or closest_days <= max_days_context):
        return ("high_text_similarity", best_msg_sim)

    if email_company and thread_company and email_company == thread_company:
        same_stage = (
            email.event_type != "other"
            and thread.event_type != "other"
            and email.event_type == thread.event_type
        )
        if same_stage and closest_days is not None and closest_days <= max_days_same_stage:
            return ("same_company_same_stage", 0.85)

    return None


def _email_matches_application(
    email: EmailEvent,
    app: LinkedInApplication,
    max_days: int = 5,
) -> tuple[str, float] | None:
    email_dt = parse_iso_datetime(email.sent_at)
    app_dt = parse_iso_datetime(app.applied_at)
    days = _days_between(email_dt, app_dt)

    email_company = normalize_company_name(email.company)
    app_company = normalize_company_name(app.company)
    email_text = f"{email.subject}\n{email.body}".lower()

    company_hit = bool(
        (email_company and app_company and email_company == app_company)
        or (app_company and len(app_company) >= 3 and app_company in email_text)
    )
    if not company_hit:
        return None

    if _is_linkedin_email(email) and (days is None or days <= max_days):
        return ("linkedin_application_notification", 0.95)

    if email.event_type == "application" and days is not None and days <= max_days:
        title_sim = _text_similarity(email.job_title or email.subject, app.job_title)
        if title_sim >= 0.35 or (app.job_title and app.job_title.lower() in email_text):
            return ("same_company_application_confirmation", max(0.85, title_sim))

    return None


def deduplicate_emails_against_linkedin(
    emails: list[EmailEvent],
    linkedin: LinkedInCollection,
    drop_unmatched_linkedin_notifications: bool = True,
) -> DedupResult:
    """Filter out emails duplicated by LinkedIn threads or applications by date and context."""
    kept: list[EmailEvent] = []
    removed: list[EmailEvent] = []
    matches: list[DedupMatch] = []

    for email in emails:
        matched: DedupMatch | None = None

        for thread in linkedin.threads:
            res = _email_matches_thread(email, thread)
            if res:
                reason, score = res
                if matched is None or score > matched.score:
                    matched = DedupMatch(
                        email_id=email.id,
                        email_subject=email.subject,
                        email_date=email.sent_at,
                        linkedin_kind="thread",
                        linkedin_id=thread.thread_id,
                        reason=reason,
                        score=round(score, 3),
                    )

        if matched is None:
            for app in linkedin.applications:
                res = _email_matches_application(email, app)
                if res:
                    reason, score = res
                    if matched is None or score > matched.score:
                        matched = DedupMatch(
                            email_id=email.id,
                            email_subject=email.subject,
                            email_date=email.sent_at,
                            linkedin_kind="application",
                            linkedin_id=app.id,
                            reason=reason,
                            score=round(score, 3),
                        )

        if matched is None and drop_unmatched_linkedin_notifications and _is_linkedin_email(email):
            addr = (email.sender_email or "").lower().strip()
            if addr in {
                "messages-noreply@linkedin.com",
                "inmail-hit-reply@linkedin.com",
                "jobs-noreply@linkedin.com",
            }:
                matched = DedupMatch(
                    email_id=email.id,
                    email_subject=email.subject,
                    email_date=email.sent_at,
                    linkedin_kind="linkedin_notification",
                    linkedin_id="",
                    reason="linkedin_mirror_notification_email",
                    score=0.9,
                )

        if matched is not None:
            removed.append(email)
            matches.append(matched)
        else:
            kept.append(email)

    return DedupResult(kept_emails=kept, removed_emails=removed, matches=matches)


def deduplicate_letters_list(
    raw_letters: list[dict[str, Any]],
    linkedin: LinkedInCollection,
) -> tuple[list[dict[str, Any]], DedupResult]:
    """Deduplicate `wrap.py` letters.json entries against LinkedIn and renumber kept letters 1..N."""
    events = [letter_dict_to_email_event(item) for item in raw_letters]
    result = deduplicate_emails_against_linkedin(events, linkedin)
    kept_raw: list[dict[str, Any]] = []
    for n, ev in enumerate(result.kept_emails, 1):
        entry = dict(ev.raw)
        entry["n"] = n
        kept_raw.append(entry)
    return kept_raw, result
