"""Turns the table of applications into numbers for the cards.

The model decides what each letter or LinkedIn thread means, this file only counts:
totals (Email + LinkedIn combined), LinkedIn breakdown, the fastest and the slowest
answer, repeated phrases. Nothing here is a guess, and whatever looks wrong in the
table is reported instead of being fixed quietly.
"""
import csv
import re
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher

from letters import NOREPLY, local

COLUMNS = ["company", "role", "applied", "answered", "result", "interviews", "letter"]
RESULTS = ("rejected", "silent", "pending", "offer")
WAITING = 30                                      # days without an answer before it counts as silence

PHRASES = {
    "unfortunately": r"unfortunately",
    "move forward / proceed": r"(mov(e|ing)|go(ing)?) (\w+ )?forward|proceed",
    "careful consideration / review": r"careful(ly)? (consider|review)",
    "other candidates": r"(other|another) (candidate|applicant)",
    "impressed": r"\bimpress(ed|ive)",
    "high volume / competitive": r"high (volume|number)|large number|overwhelming|competiti(ve|on)",
    "keep your resume on file": r"keep (your|the) (resume|résumé|cv|profile|details|application|information|data)|on file",
    "stay in touch / keep an eye on us": r"(keep|stay) in touch|keep an eye",
    "future openings": r"future (\w+ )?(opportunit|opening|role|position)|talent (pool|community)",
    "not an easy decision": r"(difficult|tough|hard|not an easy|wasn.t an easy) (decision|choice)",
    "wish you / good luck": r"wish you|best of luck|good luck|every success",
}


def linkedin_items(li_data):
    """Flatten job-related LinkedIn threads and applications into a 1-based lookup dict."""
    if not li_data:
        return {}
    entries = []
    for t in li_data.get("threads") or []:
        if not t.get("is_job_related"):
            continue
        msgs = t.get("messages") or []
        body = "\n".join(f"{m.get('subject', '')}\n{m.get('body', '')}".strip() for m in msgs).strip()
        entries.append({
            "kind": "thread",
            "id": t.get("thread_id", ""),
            "date": t.get("first_message_at") or (msgs[0].get("sent_at", "") if msgs else ""),
            "last_date": t.get("last_message_at") or (msgs[-1].get("sent_at", "") if msgs else ""),
            "company": t.get("company") or "?",
            "who": t.get("recruiter_name") or "",
            "headline": t.get("recruiter_headline") or "",
            "title": t.get("job_title") or "",
            "event_type": t.get("event_type") or "other",
            "is_inmail": bool(t.get("is_inmail")),
            "is_easy_apply": False,
            "body": body,
        })
    for a in li_data.get("applications") or []:
        entries.append({
            "kind": "application",
            "id": a.get("id", ""),
            "date": a.get("applied_at") or "",
            "last_date": a.get("applied_at") or "",
            "company": a.get("company") or "?",
            "who": "LinkedIn Jobs",
            "headline": "",
            "title": a.get("job_title") or "",
            "event_type": a.get("status") or "applied",
            "is_inmail": False,
            "is_easy_apply": bool(a.get("is_easy_apply")),
            "body": f"{a.get('job_title', '')} — {a.get('status_text') or a.get('status', 'applied')}".strip(" —"),
        })
    entries.sort(key=lambda e: e["date"] or "")
    out = {}
    for n, item in enumerate(entries, 1):
        item["n"] = n
        out[n] = item
    return out


def moment(cell, letters, where, problems, li_items=None, use_last=False):
    """Cell of the table -> (time, exact): "#12" is letter 12, "L#5" is LinkedIn item 5, rest is ISO."""
    cell = (cell or "").strip()
    if not cell:
        return None, False
    if re.fullmatch(r"#\d+", cell):
        found = letters.get(int(cell[1:]))
        if not found:
            problems.append(f"{where}: there is no letter {cell}")
            return None, False
        return local(found["date"]), True
    if re.fullmatch(r"L#\d+", cell, re.I):
        found = (li_items or {}).get(int(cell[2:]))
        if not found:
            problems.append(f"{where}: there is no LinkedIn item {cell}")
            return None, False
        stamp = found["last_date"] if use_last and found.get("last_date") else found.get("date")
        if not stamp:
            return None, False
        return local(stamp), "T" in stamp
    try:
        when = datetime.fromisoformat(re.sub(r"Z$", "+00:00", cell))
    except ValueError:
        problems.append(f"{where}: cannot read the date “{cell}”, use #letter, L#item, 2026-03-01T10:20Z or 2026-03-01")
        return None, False
    return when.astimezone(), ":" in cell


def table(path, letters, year, now, li_items=None):
    """Rows of applications.csv with real dates, and a list of what is wrong with them."""
    problems, rows = [], []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if missing := [c for c in COLUMNS if c != "role" and c not in (reader.fieldnames or [])]:
            return [], [f"applications.csv has no column: {', '.join(missing)}. The header must be {','.join(COLUMNS)}"]
        for i, raw in enumerate(reader, 2):
            company = (raw["company"] or "").strip()
            where = f"line {i} ({company or 'no company'})"
            if not company:
                problems.append(f"{where}: company is empty, write “?” if the letter does not name it")
            letter = (raw["letter"] or "").strip()
            applied, a = moment(raw["applied"], letters, where, problems, li_items, use_last=False)
            ans_ref = raw["answered"] or (letter if re.fullmatch(r"(?i)L?#\d+", letter) else "")
            answered, b = moment(ans_ref, letters, where, problems, li_items, use_last=True)
            result = (raw["result"] or "").strip().lower()
            last = answered or applied
            if not result:
                result = "pending" if last and (now - last).days < WAITING else "silent"
            if result not in RESULTS:
                problems.append(f"{where}: result is “{result}”, must be one of {', '.join(RESULTS)} or empty")
            if result == "rejected" and not answered:
                problems.append(f"{where}: rejected, but there is no date of the answer")
            if applied and answered and answered < applied:
                problems.append(f"{where}: answered before it was applied for")
            if last and year not in {d.year for d in (applied, answered) if d}:
                problems.append(f"{where}: nothing happened in {year}, remove the line")
            if not last:
                problems.append(f"{where}: no dates at all")
            calls = (raw["interviews"] or "").strip()
            if calls and not calls.isdigit():
                problems.append(f"{where}: interviews must be a number")
            source = (raw.get("source") or "").strip().lower()
            if not source:
                is_li = any(
                    re.fullmatch(r"L#\d+", (raw.get(col) or "").strip(), re.I)
                    for col in ("applied", "answered", "letter")
                )
                source = "linkedin" if is_li else "email"
            rows.append({
                "line": i, "company": company, "role": (raw.get("role") or "").strip(),
                "applied": applied, "answered": answered, "result": result, "to_minute": a,
                "calls": int(calls) if calls.isdigit() else 0, "letter": letter,
                "exact": a and b, "source": source,
            })
    for (company, letter), n in Counter((r["company"], r["letter"]) for r in rows if r["letter"]).items():
        if n > 1:
            problems.append(f"{company}: letter {letter} is used {n} times, is it the same application?")
    return rows, problems


FIRM = re.compile(r"\b(gmbh|inc|ltd|llc|limited|corp|plc|ag|se|sa|sl|bv|ab|oy|srl|spa|sas|ооо|ао)\b")
ENGINEER = re.compile(r"\b(developer|programmer|разработчик|программист)\b")      # sites rename one into another
FILLER = set("m f d w x h they she he him her all genders remote hybrid the a of and in for at".split())


def firm(name):
    return re.findall(r"\w+", FIRM.sub("", name.lower().replace("&", " and "))) or [name.lower()]


def same_firm(a, b):
    """“Nimbus” and “Nimbus Bank”, “Moss & Fern” and “Moss and Fern”, “Tidepool” and “Tidepoolapp”."""
    a, b = sorted((a, b), key=len)
    x, y = sorted(("".join(a), "".join(b)), key=len)
    return b[:len(a)] == a or x == y or len(x) > 4 and y.startswith(x)


def same_role(a, b):
    """True or False, None when a letter did not name the role."""
    a, b = (" ".join(w for w in re.findall(r"\w+", ENGINEER.sub("engineer", s.lower())) if w not in FILLER) for s in (a, b))
    if not a or not b:
        return None
    x, y = set(a.split()), set(b.split())
    levels = [{w for w in q if re.search(r"\d", w)} for q in (x, y)]
    if all(levels) and levels[0] != levels[1]:    # L3 and L4 are different jobs
        return False
    return len(x & y) / len(x | y) >= .5 or SequenceMatcher(None, a, b).ratio() >= .85


def twins(rows):
    """Pairs of lines that may be one application: same company, similar role, overlapping in time."""
    found, keys = [], [firm(r["company"]) for r in rows]
    days = lambda a, b: abs((a - b).total_seconds()) / 86400
    for i, a in enumerate(rows):
        for j in range(i + 1, len(rows)):
            b = rows[j]
            if "?" in (a["company"], b["company"]) or not same_firm(keys[i], keys[j]):
                continue
            role = same_role(a["role"], b["role"])
            at_once = a["to_minute"] and b["to_minute"] and days(a["applied"], b["applied"]) * 1440 <= 2
            if role is False and not at_once:     # two titles sent in the same minute are often one application
                continue
            first, second = sorted((a, b), key=lambda r: r["applied"] or r["answered"])
            if a["applied"] and b["applied"]:
                close = days(a["applied"], b["applied"]) <= 14
                if first["answered"] and first["answered"] <= second["applied"]:    # over, then started anew: a twin only if it is the same role and soon
                    close = role and days(first["answered"], second["applied"]) <= 7
            elif a["applied"] or b["applied"]:    # an answer that may belong to the other line
                sent, got = (a, b) if a["applied"] else (b, a)
                close = sent["applied"] <= got["answered"] and (not sent["answered"] or days(sent["answered"], got["answered"]) <= 3)
            else:
                close = days(a["answered"], b["answered"]) <= 3
            if close:
                found.append((a, b))
    return found


def human(seconds):
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h {minutes % 60} min"
    return f"{round(seconds / 86400)} days"


def slug(name, taken):
    base = re.sub(r"[^a-z0-9]+", "", name.lower())[:12] or "company"
    out, n = base, 2
    while taken.get(out, name) != name:
        out, n = f"{base}{n}", n + 1
    taken[out] = name
    return out


def linkedin_stats_block(rows, li_data, dedup_report=None):
    """Build the summary numbers for the dedicated LinkedIn card (or None if unused)."""
    li_rows = [r for r in rows if r.get("source") == "linkedin"]
    summary = (li_data or {}).get("summary") or {}
    if not li_rows and not summary:
        return None

    applied = max(len(li_rows), int(summary.get("applications") or 0))
    easy_apply = min(applied, int(summary.get("easy_apply") or 0)) if applied else int(summary.get("easy_apply") or 0)
    outreach = int(summary.get("recruiter_outreach") or 0)
    inmails = int(summary.get("inmails") or 0)
    ghosted_chats = int(summary.get("recruiter_ghosted") or 0)
    silent_li_rows = sum(r["result"] == "silent" for r in li_rows)
    ghosted = max(ghosted_chats, silent_li_rows)
    deduped = int((dedup_report or {}).get("removed_email_count") or 0)

    if not any((applied, outreach, inmails, ghosted)):
        return None

    top_phrases = summary.get("top_phrases") or []
    quote = f"“{top_phrases[0][0]}”" if top_phrases else ""
    return {
        "applied": applied,
        "easyApply": easy_apply,
        "outreach": outreach,
        "inmails": inmails,
        "ghosted": ghosted,
        "deduped": deduped,
        "quote": quote or "TODO",
        "note": "TODO",
    }


def count(rows, letters, gmail, year, extra=(), li_data=None, dedup_report=None):
    """(numbers for data.json, report for the model, timed, top, linkedin_block)."""
    by = Counter(r["result"] for r in rows)
    no = [r for r in rows if r["result"] == "rejected"]
    numbers = {
        "applied": len(rows), "silent": by["silent"], "rejected": by["rejected"], "pending": by["pending"],
        "offers": by["offer"], "interviews": sum(r["calls"] > 0 for r in rows),
    }
    robots = sum(bool(NOREPLY.search(m["addr"])) and local(m["date"]).year == year for m in letters.values())
    numbers["noreply"] = robots + int(gmail.get("noreply") or 0)

    li_block = linkedin_stats_block(rows, li_data, dedup_report)
    li_lookup = linkedin_items(li_data)

    say = [
        "NUMBERS",
        "  " + ", ".join(f"{k} {v}" for k, v in numbers.items()),
        f"  noreply is letters about applications from no-reply addresses: {robots} in the export + {int(gmail.get('noreply') or 0)} in Gmail",
    ]
    by_source = Counter(r.get("source", "email") for r in rows)
    if by_source.get("linkedin"):
        say.append(f"  by channel: email {by_source.get('email', 0)}, LinkedIn {by_source.get('linkedin', 0)}")
    if li_block:
        say += [
            "",
            "LINKEDIN",
            f"  applied {li_block['applied']} (Easy Apply {li_block['easyApply']}), recruiter outreach {li_block['outreach']} (InMail {li_block['inmails']}), ghosted {li_block['ghosted']}, deduplicated emails {li_block['deduped']}",
        ]
        top_li_phrases = ((li_data or {}).get("summary") or {}).get("top_phrases") or []
        if top_li_phrases:
            say.append("  top LinkedIn phrases: " + ", ".join(f"{p} ×{n}" for p, n in top_li_phrases))
    if pairs := twins(rows):
        tell = lambda r: (f"line {r['line']}: " + (r["role"] or "role unknown") + (f", applied {r['applied']:%b %d}" if r["applied"] else "")
                          + (f", {r['result']} {r['answered']:%b %d}" if r["answered"] else f", {r['result']}") + (f", {r['letter']}" if r["letter"] else ""))
        say += ["", "POSSIBLE DUPLICATES, compare the letters", *(f"  {a['company']}: {tell(a)} | {tell(b)}" for a, b in pairs)]
    named = [r for r in rows if r["company"] != "?"]
    top = Counter(r["company"] for r in named if r["result"] == "rejected").most_common(8)
    say += [
        "", "MOST REJECTIONS", "  " + ", ".join(f"{c} {n}" for c, n in top),
        "MOST APPLICATIONS", "  " + ", ".join(f"{c} {n}" for c, n in Counter(r["company"] for r in named).most_common(8)),
    ]

    timed = sorted((r for r in no if r["applied"] and r["exact"] and r["company"] != "?"), key=lambda r: r["answered"] - r["applied"])
    wait = lambda r: (r["answered"] - r["applied"]).total_seconds()
    line = lambda r: f"  {human(wait(r)):>12}  {r['company']}, applied {r['applied']:%b %d %H:%M}, answered {r['answered']:%a %b %d %H:%M}"
    say += ["", f"FASTEST REJECTIONS ({len(timed)} of {len(no)} have both times)", *map(line, timed[:5]), "SLOWEST REJECTIONS", *map(line, timed[:-6:-1])]
    if timed:
        say.append(f"  typical wait: {human(wait(timed[len(timed) // 2]))}; within a day: {sum(wait(r) <= 86400 for r in timed)}")

    days = [r["answered"] for r in no if r["answered"]]
    if days:
        week = Counter(d.strftime("%A") for d in days)
        busy = Counter(d.date() for d in days).most_common(3)
        night = [r for r in no if r["answered"] and (r["answered"].hour >= 23 or r["answered"].hour < 7) and r["exact"]]
        rest = [r for r in no if r["answered"] and r["answered"].weekday() > 4]
        names = lambda q, f: ", ".join(f"{r['company']} ({r['answered']:{f}})" for r in q[:8]) or "none"
        dates = sorted({d.date() for d in days})
        gap = max(((b - a).days, a, b) for a, b in zip(dates, dates[1:])) if len(dates) > 1 else None
        say += [
            "", "WHEN THEY SAY NO (local time)", "  " + ", ".join(f"{d} {n}" for d, n in week.most_common()),
            "  busiest days: " + ", ".join(f"{d:%b %d} {n}" for d, n in busy),
            f"  weekend: {names(rest, '%a %b %d %H:%M')}", f"  night: {names(night, '%b %d %H:%M')}",
        ]
        if gap:
            say.append(f"  longest break between rejections: {gap[0]} days, {gap[1]:%b %d} to {gap[2]:%b %d}")
    late = [r for r in no if r["calls"]]
    say += ["", "REJECTED AFTER AN INTERVIEW", "  " + (", ".join(f"{r['company']} ({r['calls']})" for r in late) or "none")]
    ghosts = [r for r in rows if r["result"] == "silent" and r["calls"]]
    say += ["SILENT AFTER AN INTERVIEW", "  " + (", ".join(f"{r['company']} ({r['calls']})" for r in ghosts) or "none")]

    texts = {}
    for r in no:
        ref = r["letter"]
        if re.fullmatch(r"#\d+", ref) and int(ref[1:]) in letters:
            texts[ref] = re.sub(r"\s+", " ", letters[int(ref[1:])]["body"])
        elif re.fullmatch(r"L#\d+", ref, re.I) and int(ref[2:]) in li_lookup:
            texts[ref] = re.sub(r"\s+", " ", li_lookup[int(ref[2:])]["body"])
    ids = {r["letter"] for r in no if r["letter"] and not re.fullmatch(r"(?i)L?#\d+", r["letter"])}
    say += ["", f"PHRASES, rejections that contain them (export+LinkedIn: {len(texts)}, Gmail: {len(ids)})"]
    online = gmail.get("phrases") or {}
    for title, pattern in {**PHRASES, **{p: p for p in extra}, **{p: None for p in online if p not in PHRASES and p not in extra}}.items():
        here = sum(bool(re.search(pattern, t, re.I)) for t in texts.values()) if pattern else 0
        there = len(ids & set(online.get(title, ())))
        if here + there:
            say.append(f"  {here + there:>3}  {title}" + (f"  ({here} + {there})" if online else ""))
    if ids and not online:
        say.append("  Gmail letters are not searched yet: put the search results into gmail.json")
    return numbers, "\n".join(say), timed, top, li_block


def draft(numbers, timed, top, year, lang, li_block=None):
    """First data.json: numbers are in place, everything the model writes is marked TODO."""
    taken = {}
    best = [[slug(c, taken), n] for c, n in top[:5]]
    ends = [{"id": slug(r["company"], taken), "value": f"TODO {human((r['answered'] - r['applied']).total_seconds())}", "note": "TODO"}
            for r in ([timed[0], timed[-1]] if len(timed) > 1 else timed)] + [None, None]
    return {
        "lang": lang, "name": "TODO", "year": year, **numbers,
        "track": {"lines": ["TODO", "TODO", "TODO"], "plays": 0, "note": "TODO"} if numbers["rejected"] else None,
        "top": best, "topNote": "TODO", "fastest": ends[0], "longest": ends[1],
        "archetype": ["TODO", "TODO"],
        "translate": [["TODO", "TODO", 0]] * 3 if numbers["rejected"] else None,
        "ghostNote": "TODO",
        "linkedin": li_block,
        "series": {"id": "TODO", "days": 0, "review": ["TODO", "TODO", "TODO"], "episodes": [["TODO", "TODO"]] * 3, "finale": "TODO"},
        "bingo": [["TODO", 0]] * 9,
        "companies": {i: c for i, c in taken.items()},
    }
