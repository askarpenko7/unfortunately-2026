"""Job-search classifier and statistics builder for LinkedIn threads and applications."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import re

from .models import LinkedInCollection, LinkedInThread, parse_iso_datetime

RECRUITER_HEADLINE_RE = re.compile(
    r"\b(recruit(?:er|ing|ment)|talent\s+acquisition|sourcer|sourcing|hr\b|hrbp|"
    r"people\s+(?:partner|ops|operations)|hiring\s+manager|staffing|headhunter|"
    r"рекрутер|подбор\w*\s+персонал|эйчар|нанимающ\w*\s+менеджер)\b",
    re.IGNORECASE,
)

JOB_CONTEXT_RE = re.compile(
    r"\b(roles?|positions?|opportunit(?:y|ies)|vacanc(?:y|ies)|openings?|interviews?|screening|intro\s+call|"
    r"resumes?|cv|portfolio|hiring|candidates?|applications?|offers?|compensation|salary|"
    r"take[- ]?home|technical\s+(?:interview|round|screen)|recruiters?|inmail|"
    r"ваканси\w*|позици\w*|предложени\w*|собеседовани\w*|интервью|созвон\w*|"
    r"резюме|кандидат\w*|отклик\w*|оффер\w*|тестов\w*|вилк\w*|зарплат\w*|нанима\w*)\b",
    re.IGNORECASE,
)

REJECTION_RE = re.compile(
    r"(unfortunately|move(?:d)?\s+forward\s+with\s+other\s+candidates?|decided\s+not\s+to\s+proceed|"
    r"not\s+selected|position\s+(?:has\s+been\s+)?(?:filled|closed|put\s+on\s+hold)|"
    r"won't\s+be\s+moving\s+forward|went\s+with\s+another\s+candidate|"
    r"к\s+сожалению|решили\s+продолжить\s+с\s+другим|не\s+сможем\s+продолжить|"
    r"ваканси\w*\s+(?:закрыт|на\s+паузе|заморож)|выбрали\s+другого|отказ)",
    re.IGNORECASE,
)

INTERVIEW_RE = re.compile(
    r"(schedule\s+(?:a|an)\s+(?:call|chat|interview)|invite\s+you\s+to\s+(?:a|an)?\s*interview|"
    r"technical\s+(?:interview|screen|round)|hiring\s+manager\s+(?:call|round)|"
    r"calendly\.com|zoom\.us|meet\.google\.com|teams\.microsoft\.com|"
    r"приглас\w*\s+на\s+(?:собеседовани|интервью|созвон)|удобно\s+созвониться|"
    r"техническ\w*\s+(?:собеседовани|интервью)|скриннинг|этап\s+интервью)",
    re.IGNORECASE,
)

OFFER_RE = re.compile(
    r"(job\s+offer|pleased\s+to\s+offer|extend\s+(?:an?\s+)?offer|offer\s+letter|"
    r"сделать\s+оффер|готовы\s+сделать\s+оффер|направляем\s+оффер|рады\s+предложить\s+оффер)",
    re.IGNORECASE,
)

COMPANY_AT_RE = re.compile(
    r"(?:\b(?:at|@|from|with|в|из)\s+)([A-ZА-ЯЁ][A-Za-zА-Яа-яЁё0-9&.\- ]{1,36}?)(?=[,|•·\n\r.;!?()]|$)"
)

COMMON_LINKEDIN_PHRASES = [
    ("I came across your profile", re.compile(r"came\s+across\s+your\s+profile|наткнул\w*\s+на\s+ваш\s+профиль", re.I)),
    ("We have an exciting opportunity", re.compile(r"exciting\s+(?:opportunity|role)|интересн\w*\s+(?:ваканси|позици|предложени)", re.I)),
    ("Quick 15-minute chat?", re.compile(r"quick\s+(?:15[- ]?min|chat|call)|коротк\w*\s+созвон|звонок\s+на\s+15", re.I)),
    ("Are you open to new opportunities?", re.compile(r"open\s+to\s+new\s+opportunit|рассматриваете\s+(?:ли\s+)?нов\w*\s+предложени", re.I)),
    ("Great background!", re.compile(r"(?:great|impressive|strong)\s+(?:background|profile|experience)|впечатляющ\w*\s+опыт|классный\s+профиль", re.I)),
    ("Unfortunately", REJECTION_RE),
]


def extract_company_from_text(headline: str, text: str) -> str:
    for source in (headline, text[:500]):
        if not source:
            continue
        m = COMPANY_AT_RE.search(source)
        if m:
            candidate = m.group(1).strip(" .,-|")
            candidate = re.sub(r"\s+(?:and|for|to|as|we|и|на|для|в)$", "", candidate, flags=re.I).strip()
            if 2 <= len(candidate) <= 40 and candidate.lower() not in {"linkedin", "your", "our", "the", "this"}:
                return candidate
    return ""


def normalize_company_name(name: str) -> str:
    if not name:
        return ""
    s = name.lower().strip()
    s = re.sub(r"\b(inc|llc|ltd|corp|corporation|gmbh|ag|bv|ooo|ооо|ао|пао|зао|limited|co|group|technologies|tech)\b\.?", "", s)
    s = re.sub(r"[^a-zа-яё0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def classify_thread(thread: LinkedInThread, now: datetime | None = None) -> LinkedInThread:
    now = now or datetime.now(timezone.utc)
    if not thread.messages:
        return thread

    combined_text = "\n".join(
        f"{m.subject}\n{m.body}".strip() for m in thread.messages if m.subject or m.body
    )
    other_headlines = " ".join(m.sender_headline for m in thread.messages if not m.is_from_me and m.sender_headline)
    headline = thread.recruiter_headline or other_headlines

    has_recruiter_headline = bool(RECRUITER_HEADLINE_RE.search(headline))
    has_job_keywords = bool(JOB_CONTEXT_RE.search(combined_text))
    has_rejection = bool(REJECTION_RE.search(combined_text))
    has_offer = bool(OFFER_RE.search(combined_text))
    has_interview = bool(INTERVIEW_RE.search(combined_text))
    thread.is_job_related = bool(
        thread.is_inmail or has_recruiter_headline or has_job_keywords or has_rejection or has_offer or has_interview
    )

    first_msg = thread.messages[0]
    last_msg = thread.messages[-1]
    has_from_me = any(m.is_from_me for m in thread.messages)
    has_from_other = any(not m.is_from_me for m in thread.messages)

    thread.is_recruiter_outreach = bool(thread.is_job_related and not first_msg.is_from_me)
    thread.has_user_reply = bool(has_from_me and has_from_other)

    last_dt = parse_iso_datetime(last_msg.sent_at)
    is_stale = bool(last_dt and (now - last_dt) >= timedelta(days=14))

    thread.user_ghosted_recruiter = bool(thread.is_recruiter_outreach and not has_from_me)
    thread.recruiter_ghosted_user = bool(
        thread.is_job_related and last_msg.is_from_me and is_stale and not has_rejection and not has_offer
    )

    if not thread.company:
        thread.company = extract_company_from_text(headline, combined_text)

    if not thread.is_job_related:
        thread.event_type = "other"
    elif has_offer:
        thread.event_type = "offer"
    elif has_rejection:
        thread.event_type = "rejection"
    elif has_interview:
        thread.event_type = "interview"
    elif thread.recruiter_ghosted_user:
        thread.event_type = "ghosted"
    elif thread.is_recruiter_outreach:
        thread.event_type = "outreach"
    else:
        thread.event_type = "application"

    return thread


def classify_and_summarize(collection: LinkedInCollection, now: datetime | None = None) -> LinkedInCollection:
    now = now or parse_iso_datetime(collection.period_end) or datetime.now(timezone.utc)
    for thread in collection.threads:
        classify_thread(thread, now=now)

    job_threads = [t for t in collection.threads if t.is_job_related]
    outreach_threads = [t for t in job_threads if t.is_recruiter_outreach]
    inmail_threads = [t for t in job_threads if t.is_inmail]
    replied_threads = [t for t in job_threads if t.has_user_reply]
    recruiter_ghosted = [t for t in job_threads if t.recruiter_ghosted_user]
    user_ghosted = [t for t in job_threads if t.user_ghosted_recruiter]
    interview_threads = [t for t in job_threads if t.event_type == "interview"]
    rejection_threads = [t for t in job_threads if t.event_type == "rejection"]
    offer_threads = [t for t in job_threads if t.event_type == "offer"]

    apps = collection.applications
    easy_apply = [a for a in apps if a.is_easy_apply]
    viewed_apps = [a for a in apps if a.status in {"viewed", "resume_downloaded"}]
    rejected_apps = [a for a in apps if a.status == "rejected"]

    company_counts: Counter[str] = Counter()
    for t in job_threads:
        if t.company:
            company_counts[t.company] += 1
    for a in apps:
        if a.company:
            company_counts[a.company] += 1

    phrase_counts: Counter[str] = Counter()
    for t in job_threads:
        body = "\n".join(m.body for m in t.messages if not m.is_from_me)
        for label, pattern in COMMON_LINKEDIN_PHRASES:
            if pattern.search(body):
                phrase_counts[label] += 1

    collection.summary = {
        "total_threads": len(collection.threads),
        "total_messages": sum(len(t.messages) for t in collection.threads),
        "job_threads": len(job_threads),
        "job_messages": sum(len(t.messages) for t in job_threads),
        "applications": len(apps),
        "easy_apply": len(easy_apply),
        "viewed_applications": len(viewed_apps),
        "rejected_applications": len(rejected_apps),
        "recruiter_outreach": len(outreach_threads),
        "inmails": len(inmail_threads),
        "replied_threads": len(replied_threads),
        "recruiter_ghosted": len(recruiter_ghosted),
        "user_ghosted": len(user_ghosted),
        "interviews": len(interview_threads),
        "rejections": len(rejection_threads) + len(rejected_apps),
        "offers": len(offer_threads),
        "top_companies": company_counts.most_common(5),
        "top_phrases": phrase_counts.most_common(3),
    }
    return collection
