"""Puts data and texts into page.html and checks everything the cards would lie about.

The page is English by default. Texts of other languages live in lang/<code>.json,
next to the skill or in the working folder. Plural forms are named as in CLDR
(one, two, few, many, other). The page picks the font and the writing direction
from the language code itself.
"""
import json
import random
import re
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
FORMS = {"zero", "one", "two", "few", "many", "other"}
THEMES = ("classic", "swiss", "avantgarde", "careerboy")


class Wrong(Exception):
    """Something to fix before the page can be built; the text says what."""


def block(page, name):
    """Borders of the piece between /*NAME:START*/ and /*NAME:END*/."""
    start, end = f"/*{name}:START*/", f"/*{name}:END*/"
    if page.count(start) != 1 or page.count(end) != 1:
        raise Wrong(f"page.html has lost its {name} marks")
    return page.index(start) + len(start), page.index(end)


def insert(page, name, value):
    a, b = block(page, name)
    return page[:a] + json.dumps(value, ensure_ascii=False, indent=2).replace("</", "<\\/") + page[b:]


def template():
    return (SKILL / "page.html").read_text(encoding="utf-8")


def english():
    page = template()
    a, b = block(page, "TEXT")
    return json.loads(page[a:b])


def slots(s):
    return sorted(set(re.findall(r"\{\w+\}", s)))


def compare(en, tr, path=""):
    """How a translation differs from English in structure; an empty list if it does not."""
    if isinstance(en, dict) and "other" in en:
        if not isinstance(tr, dict) or "other" not in tr or not set(tr) <= FORMS:
            return [f"{path}: needs plural forms, “other” is required"]
        known = slots(en["other"])
        bad = [k for k, v in tr.items() if not set(slots(v)) <= set(known)]
        if slots(tr["other"]) != known:
            bad.append("other")
        return [f"{path}.{k}: must keep {known}" for k in dict.fromkeys(bad)]
    if isinstance(en, dict):
        if not isinstance(tr, dict):
            return [f"{path}: must be a section"]
        odd = [f"{path}.{k}: {'not translated' if k in en else 'unknown key'}".lstrip(".") for k in en.keys() ^ tr.keys()]
        return odd + [e for k in en.keys() & tr.keys() for e in compare(en[k], tr[k], f"{path}.{k}".lstrip("."))]
    if isinstance(en, list):
        if not isinstance(tr, list) or len(tr) != len(en) and path != "intro.hello":
            return [f"{path}: must have {len(en)} lines"]
        return [] if slots(" ".join(tr)) == slots(" ".join(en)) else [f"{path}: must keep {slots(' '.join(en))}"]
    if not isinstance(tr, str) or not tr.strip():
        return [f"{path}: empty"]
    return [] if slots(tr) == slots(en) else [f"{path}: must keep {slots(en)}"]


def find_lang(lang, folders):
    """File with the texts of a language: es-MX is looked for as es-MX, then as es."""
    for code in dict.fromkeys([lang, lang.split("-")[0]]):
        for folder in folders:
            if (folder / f"{code}.json").exists():
                return folder / f"{code}.json"
    return None


def texts(lang, folders):
    en = english()
    if lang.split("-")[0] == en["lang"]:
        return {**en, "lang": lang}
    file = find_lang(lang, folders)
    if not file:
        raise Wrong(f"No texts for “{lang}” yet. Run: wrap.py texts {lang}, then translate the file it creates")
    found = json.loads(file.read_text(encoding="utf-8"))
    if errors := compare(en, found):
        raise Wrong(f"{file}:\n  " + "\n  ".join(sorted(errors)))
    ours, theirs = dict(strings(en)), dict(strings(found))
    if sum(theirs.get(k) == v for k, v in ours.items()) > len(ours) / 2:
        raise Wrong(f"{file} is still in English, translate the values")
    return {**found, "lang": lang}


def strings(value, path=""):
    """Every string of the data with its place: top.0, bingo.4.0 and so on."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, (dict, list)):
        for k, v in value.items() if isinstance(value, dict) else enumerate(value):
            yield from strings(v, f"{path}.{k}".lstrip("."))


def check(d, names=()):
    """Raises Wrong if the cards would show something false; returns advice about the rest."""
    bad, advice = [], []
    need = lambda ok, text: ok or bad.append(text)
    if todo := [p for p, s in strings(d) if "TODO" in s]:
        raise Wrong("Still TODO in data.json: " + ", ".join(todo))
    for k in ("year", "applied", "silent", "rejected", "pending", "offers", "interviews", "noreply"):
        need(isinstance(d.get(k), int) and d[k] >= 0, f"{k}: must be a number")
    if bad:
        raise Wrong("\n".join(bad))

    total = d["silent"] + d["rejected"] + d["pending"] + d["offers"]
    need(d["applied"] > 0, "applied: nothing to show without applications")
    need(total == d["applied"], f"silent + rejected + pending + offers = {total}, but applied is {d['applied']}")
    need(d["interviews"] <= d["applied"], "interviews: more than applications")
    top, series, waits = d.get("top") or [], d.get("series"), [d[k] for k in ("fastest", "longest") if d.get(k)]
    need(len(top) <= 5, "top: at most 5 companies")
    need([n for _, n in top] == sorted((n for _, n in top), reverse=True), "top: must go from more rejections to fewer")
    need(sum(n for _, n in top) <= d["rejected"], "top: more rejections than there are in total")
    if d.get("track"):
        need(len(d["track"]["lines"]) == 3, "track.lines: must be 3")
        need(0 < d["track"]["plays"] <= d["rejected"], "track.plays: must be a count of rejections with this phrase")
    if d.get("translate"):
        need(len(d["translate"]) == 3, "translate: must be 3 phrases, or null to skip the card")
        need(all(n > 0 for *_, n in d["translate"]), "translate: every phrase must have a real count")
    if series:
        need(3 <= len(series["episodes"]) <= 6, "series.episodes: from 3 to 6, or series: null to skip the card")
        need(len(series["review"]) == 3, "series.review: must be 3 lines")
        need(series["days"] > 0, "series.days: must be a number of days")
    if d.get("bingo"):
        need(len(d["bingo"]) == 9, "bingo: must be 9 cells")
    if li := d.get("linkedin"):
        need(isinstance(li, dict), "linkedin: must be an object or null")
        if isinstance(li, dict):
            for k in ("applied", "easyApply", "outreach", "inmails", "ghosted"):
                need(isinstance(li.get(k), int) and li[k] >= 0, f"linkedin.{k}: must be a non-negative number")
            if isinstance(li.get("applied"), int) and isinstance(li.get("easyApply"), int) and li["applied"] > 0:
                need(li["easyApply"] <= li["applied"], "linkedin.easyApply: more than linkedin.applied")
            if li.get("deduped") is not None:
                need(isinstance(li["deduped"], int) and li["deduped"] >= 0, "linkedin.deduped: must be a non-negative number")
    need(len(d.get("archetype") or []) == 2, "archetype: must be 2 lines")
    companies = d.get("companies") or {}
    for i in dict.fromkeys([i for i, _ in top] + [w["id"] for w in waits] + ([series["id"]] if series else [])):
        need(isinstance(companies.get(i), str) and companies[i].strip(), f"companies.{i}: needs the name of the company")
    if bad:
        raise Wrong("\n".join(bad))

    # Hiding names covers only the companies section: a name inside a joke would stay on the picture.
    known = {n for n in [*names, *companies.values()] if len(n) > 2}
    for place, s in strings({k: v for k, v in d.items() if k != "companies"}):
        advice += [f"{place}: “{n}” stays visible when names are hidden" for n in known if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", s)]
    limits = [(r"bingo\.\d\.0", 34), (r"translate\.\d\.0", 40), (r"translate\.\d\.1", 34),
              (r"series\.episodes\.\d\.0", 34), (r"track\.lines\.\d", 30), (r"(topNote|ghostNote|track\.note|linkedin\.note)", 60),
              (r"linkedin\.quote", 42), (r"archetype\.\d", 14)]
    for place, s in strings(d):
        advice += [f"{place}: {len(s)} characters, over {n} gets tiny on the card" for pattern, n in limits if re.fullmatch(pattern, place) and len(s) > n]
    return advice


def build(data, out, folders, names=()):
    # older tables kept a nickname next to the name
    data = {**data, "companies": {i: c[0] if isinstance(c, list) and c else c for i, c in (data.get("companies") or {}).items()}}
    advice = check(data, names)
    theme = data.get("theme") if data.get("theme") in THEMES else random.choice(THEMES)
    page = insert(insert(template(), "TEXT", texts(data.get("lang") or "en", folders)), "DATA", data)
    if "/*THEME:START*/" in page:
        page = insert(page, "THEME", theme)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return advice
