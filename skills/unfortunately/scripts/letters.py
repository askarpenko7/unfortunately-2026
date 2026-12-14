"""Reads exported mail and keeps the letters about job applications.

Understands .mbox files, Apple Mail .mbox folders, Google Takeout archives
(.zip, .tgz, no need to unpack), .eml and .emlx. Reads one letter at a time, so
a mailbox of many gigabytes is fine. Nothing is unpacked or changed.
"""
import html
import os
import re
import tarfile
import zipfile
import zlib
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.parser import BytesHeaderParser, BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

CANNOT = {".pst", ".ost", ".olm", ".msg"}
DAMAGED = (zipfile.BadZipFile, tarfile.TarError, zlib.error, EOFError, OSError, RuntimeError)
BROKEN = "damaged, or the download is not finished"
IGNORE = {".html", ".json", ".csv", ".pdf", ".png", ".jpg", ".txt", ".plist"}
SPLIT = re.compile(rb"^From \S.*\d\d:\d\d.*\d{4}( +[+-]\d{4})?\s*$")

# Services that send hiring letters for companies: everything from them counts.
HOSTS = (
    "greenhouse.io greenhouse-mail.io lever.co ashbyhq.com workable.com workablemail.com smartrecruiters.com "
    "teamtailor.com teamtailor-mail.com recruitee.com myworkday.com personio.de personio.com bamboohr.com icims.com "
    "jobvite.com breezy.hr taleo.net successfactors.com successfactors.eu join.com traffit.com hackerrank.com "
    "codility.com hh.ru infojobs.net pinpointhq.com welcomekit.co comeet-notifications.com jazzhr.com applytojob.com"
).split()

# Words of hiring letters. Other languages are added with --words.
WORDS = re.compile("|".join([
    r"\bapplication (for|to|at|with|status|update|received)|your application|you(r| have|'ve|’ve)? appl(y|ied|ying)\b|\bapplying (to|for|at|with)\b|application was sent",
    r"\bcandida(te|cy|tes)\b|recruit(er|ing|ment)|talent (acquisition|team|partner)|hiring (team|manager|process)|job offer|offer letter|vacanc(y|ies)",
    r"\binterview|take-?home|technical (test|assessment|screen)|other candidates|position of|for the (role|position)",
    r"отклик|ваканси|собеседовани|кандидат|рекрут|резюме|тестово|оффер",
    r"вакансі|співбесід|кандидатур|рекрутер",
    r"candidatur|vacante|entrevista|proceso de selección|processo seletivo|\bvaga\b|colloquio|selezione",
    r"bewerbung|vorstellungsgespräch|stellenangebot|entretien|recrutement",
    r"rekrutac|aplikac|rozmow[aęy] kwalif|sollicitat|vacature|başvuru|mülakat",
    r"応募|選考|面接|採用|应聘|应征|面试|招聘|지원서|면접|채용|توظيف|مقابلة|الوظيفة|आवेदन|साक्षात्कार",
]), re.I)

# Job alerts and digests: they talk about work, but nobody answers anyone there.
ALERTS = re.compile("|".join([
    r"job alert|jobs? (for|near|matching|similar|you may)|new jobs?\b|recommended jobs?|\d+\+? (new )?jobs|jobs? of the (day|week)|is hiring|are hiring|top job picks",
    r"newsletter|digest|webinar|жоб-?алерт|новые вакансии|подходящи[ех] ваканси|вакансии (для вас|дня|недели)|\d+ ваканси[йи]",
    r"nuevas ofertas|ofertas de empleo|empleos? para ti|neue jobs|stellenanzeigen|nouvelles offres|offres d'emploi",
]), re.I)

# Calendar invitations: an interview often shows up in the mail only as one of these.
INVITES = re.compile(r"^(\w+ )?(invitation|invitación|einladung|convite|invito|приглашение|запрошення|zaproszenie|uitnodiging|davet)\b.{0,12}:", re.I)

# Where the decision usually sits; shown even when it is far down the letter.
DECISION = re.compile("|".join([
    r"unfortunately|regret to|not (be )?(mov|proceed|progress|select|success)|other candidates|another candidate|won.t be|decided (not )?to|no longer|pleased to offer|on hold",
    r"к сожалению|не готовы|отказ|другого кандидата|на жаль|leider|absage|malheureusement|regret|lamentablemente|desafortunadamente|infelizmente|purtroppo|niestety|helaas|maalesef|残念|遗憾|抱歉|아쉽|للأسف|खेद",
]), re.I)

NOREPLY = re.compile(r"no[-_.]?reply|do[-_.]?not[-_.]?reply|no[-_.]?responder|ne[-_.]?pas[-_.]?repondre|nicht[-_.]?antworten", re.I)
QUOTED = re.compile(r"\n(On\b.{5,200}\bwrote|.{5,200}\b(написала?|пише|escribió|a écrit|schrieb|ha scritto|escreveu)\b.{0,20}):|\n-{2,} ?(Original Message|Forwarded)|\n_{10,}", re.I)
INVISIBLE = re.compile("[­͏​-‏⁠-⁤⠀﻿]")


def header(message, name):
    raw = next((v for k, v in message.raw_items() if k.lower() == name), "")
    raw = str(raw).encode("utf-8", "surrogateescape").decode("utf-8", "replace")   # some senders skip the encoding
    try:
        raw = str(make_header(decode_header(raw)))
    except Exception:
        pass
    return re.sub(r"\s+", " ", raw).strip()


def part_text(part):
    raw = part.get_payload(decode=True) or b""
    for charset in (part.get_content_charset(), "utf-8", "latin-1"):
        try:
            return raw.decode(charset)
        except (LookupError, TypeError, UnicodeDecodeError):
            pass
    return ""


def strip_html(s):
    s = re.sub(r"(?is)<(style|script|head|title)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<(br|/p|/div|/tr|/li|/h\d)[^>]*>", "\n", s)
    return html.unescape(re.sub(r"<[^>]+>", " ", s))


def body(message):
    plain, rich = [], []
    for part in message.walk():
        if part.is_multipart() or part.get_filename():
            continue
        kind = part.get_content_type()
        if kind == "text/plain":
            plain.append(part_text(part))
        elif kind == "text/html":
            rich.append(strip_html(part_text(part)))
    a, b = "\n".join(plain).strip(), "\n".join(rich).strip()
    s = INVISIBLE.sub("", a if len(a) >= 120 or not b else b)
    s = "\n".join(line for line in s.splitlines() if not line.startswith(">"))
    s = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\xa0]+", " ", s)).strip()
    cut = QUOTED.search(s, 80)
    return s[:cut.start()].strip() if cut else s


def split_mbox(lines):
    """Letters of an mbox one by one. A letter starts with a "From " line after a blank one."""
    part, blank, inside = [], True, False
    for line in lines:
        if blank and line.startswith(b"From ") and SPLIT.match(line):
            if part:
                yield b"".join(part)
            part, inside = [], True
        elif inside:
            part.append(line[1:] if line.startswith(b">From ") else line)
        blank = not line.strip()
    if part:
        yield b"".join(part)


def from_file(name, file):
    """Raw letters of one open file; None if it is not mail."""
    low = name.lower()
    if low.endswith(".eml"):
        return iter([file.read()])
    if low.endswith(".emlx"):                     # the first line is the length, a plist follows the letter
        size = file.readline().strip()
        return iter([file.read(int(size))]) if size.isdigit() else None
    first = file.readline()
    if not first.startswith(b"From "):
        return None

    def lines():
        yield first
        yield from file
    return split_mbox(lines())


def archive(path):
    """(name, raw letters) of every mailbox inside a .zip or .tgz."""
    mail = (".mbox", ".eml", ".emlx", "/mbox")
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.filename.lower().endswith(mail):
                    with z.open(info) as f:
                        yield info.filename, from_file(info.filename, f)
    else:
        with tarfile.open(path, "r|*") as t:
            for info in t:
                if info.isfile() and info.name.lower().endswith(mail):
                    yield info.name, from_file(info.name, t.extractfile(info))


def sources(folder):
    """(name, raw letters) for every mailbox in the folder, (name, reason) for what cannot be read."""
    walk = os.walk(folder, followlinks=True)      # a link to the export is as good as the export
    for path in sorted(Path(root) / f for root, _, files in walk for f in files):
        low, name = path.suffix.lower(), str(path.relative_to(folder))
        if any(p.startswith(".") for p in path.relative_to(folder).parts) or low in IGNORE:
            continue
        if low in CANNOT:
            yield name, "this format cannot be read, see export.md"
        elif low in (".zip", ".tgz", ".tar") or name.lower().endswith(".tar.gz"):
            try:
                for inner, raw in archive(path):
                    yield f"{name}/{inner}", raw or iter(())
            except DAMAGED:
                yield name, BROKEN
        else:
            with open(path, "rb") as f:
                found = from_file(name, f)
                if found:
                    yield name, found


def host_of(addr):
    return addr.rsplit("@", 1)[-1]


def is_hiring(letter, extra, senders):
    host = host_of(letter["addr"])
    if any(host == h or host.endswith("." + h) for h in senders):
        return "job"
    if ALERTS.search(letter["subj"]):
        return "alert"
    if INVITES.search(letter["subj"]):
        return "job"
    if any(host == h or host.endswith("." + h) for h in HOSTS):
        return "job"
    text = f"{letter['name']}\n{letter['subj']}\n{letter['body'][:3000]}"
    return "job" if WORDS.search(text) or extra and extra.search(text) else "other"


def read(folders, since, until, words=(), senders=()):
    """(letters about applications, letters skipped as job alerts, all the rest, report by file)."""
    extra = re.compile("|".join(map(re.escape, words)), re.I) if words else None
    out, seen, files = {"job": [], "alert": [], "other": []}, set(), []

    def take(data):
        """Sorts one raw letter; True if it belongs to the year."""
        head = BytesHeaderParser().parsebytes(data)
        try:
            when = parsedate_to_datetime(header(head, "date"))
            when = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except (TypeError, ValueError, IndexError, OverflowError):
            return False
        if not since <= when < until:
            return False
        who, addr = parseaddr(header(head, "from"))
        letter = {"date": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "name": who, "addr": addr.lower(), "subj": header(head, "subject")}
        key = header(head, "message-id") or (letter["date"], letter["addr"], letter["subj"])
        if key not in seen:
            seen.add(key)
            letter["body"] = body(BytesParser().parsebytes(data))
            out[is_hiring(letter, extra, senders)].append(letter)
        return True

    for name, raw in (found for folder in folders for found in sources(folder)):
        if isinstance(raw, str):
            files.append(f"{name}: {raw}")
            continue
        fits, note = [], ""
        try:
            for data in raw:
                fits.append(take(data))
        except DAMAGED:
            note = f"; {BROKEN}, read up to the break"
        files.append(f"{name}: {len(fits)} letters, {sum(fits)} from the right year{note}")
    out["job"].sort(key=lambda m: m["date"])
    for n, letter in enumerate(out["job"], 1):
        letter["n"] = n
    return out["job"], out["alert"], out["other"], files


def local(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()


def excerpt(letter, size=420):
    """The beginning of a letter, plus the place with the decision if it comes later."""
    s = re.sub(r"\s+", " ", letter["body"])
    found = DECISION.search(s)
    if len(s) <= size or not found or found.start() < size - 80:
        return s[:size] + ("…" if len(s) > size else "")
    a = max(size // 2, found.start() - 60)
    return f"{s[:size // 2]}… {s[a:a + 260]}…"
