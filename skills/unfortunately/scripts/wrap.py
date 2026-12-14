#!/usr/bin/env python3
"""Unfortunately: a year of job search as a set of stories.

    wrap.py start                       prepare the folder, say what is already there
    wrap.py read [--words a,b] [--from example.com] [--no-dedup]
                                        read exported mail, keep letters about applications
    wrap.py show 1 40                   letters 1 to 40, short; show 57 is one letter in full
    wrap.py linkedin status|ingest|import|show|dedup [--no-dedup]
                                        optional LinkedIn ingestion (built-in browser JSON or export) & dedup
    wrap.py count [--lang es] [--phrase "a|b"]
                                        numbers from applications.csv; a phrase is a pattern
    wrap.py texts de                    file with the texts of the page, to translate
    wrap.py build                       make the page
    wrap.py demo [ru]                   make the page with made-up data
    wrap.py open mail|linkedin|page|table|demo
                                        show it to the person

Everything lives in ~/unfortunately, or in ./unfortunately when the assistant may not
write to the home folder. These scripts send nothing anywhere. --year 2025 before the
command takes another year.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import facts
import letters
import page
from linkedin.browser_ingest import ingest_browser_json
from linkedin.classifier import classify_and_summarize
from linkedin.dedup import deduplicate_letters_list
from linkedin.export_importer import import_linkedin_export
from linkedin.models import LinkedInCollection

USUAL = Path.home() / "unfortunately"
KEEP_OUT = "*\n"                                  # .gitignore: letters must not get into anyone's repository


def keep_out(folder):
    if not (folder / ".gitignore").exists():
        (folder / ".gitignore").write_text(KEEP_OUT, encoding="utf-8")


def workplace():
    """The folder where everything is kept. Some assistants, Codex for one, may write only next to the chat."""
    if given := os.environ.get("UNFORTUNATELY_DIR"):
        return Path(given).expanduser()
    near = Path.cwd() / "unfortunately"
    mark = near / ".gitignore"
    tries = [USUAL, near]
    if mark.is_file():
        # ours: work begun here stays here, even if one command gets more rights than the others; not ours: hands off
        tries = [near] if mark.read_text(encoding="utf-8", errors="replace") == KEEP_OUT else [USUAL]
    for folder in tries:
        try:
            folder.mkdir(exist_ok=True)
            with tempfile.TemporaryFile(dir=folder):
                pass                              # the only sure way to learn that writing is allowed
            keep_out(folder)
            return folder
        except OSError:
            continue
    raise page.Wrong(f"No permission to write to {' or '.join(map(str, tries))}. Ask the person to allow it, "
                     "or put the path of a folder where you can write into UNFORTUNATELY_DIR before each command")


def default_year():
    now = datetime.now()
    return now.year - (now.month < 3)             # in January people sum up the year that has just ended


def size(path):
    n = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else path.stat().st_size
    return f"{n / 1e6:.1f} MB"


def load(path, empty):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else empty


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(payload)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def show_to_person(path):
    if not path.exists():
        raise page.Wrong(f"{path} is not there yet")
    if os.environ.get("UNFORTUNATELY_NO_OPEN"):
        return print(f"Would open {path}")
    if sys.platform == "win32":
        os.startfile(path)
    else:
        done = subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)], capture_output=True)
        if done.returncode:
            raise page.Wrong(f"Could not open it here, ask the person to open {path}")
    print(f"Opened {path}")


class Work:
    def __init__(self, year, home):
        self.year, self.home, self.dir = year, home, home / str(year)
        self.mail, self.langs = home / "mail", [home / "lang", page.SKILL / "lang"]
        self.linkedin_dir = home / "linkedin"
        # an export dropped into the usual place counts too
        self.mails = [self.mail] + [m for m in [USUAL / "mail"] if m != self.mail and not os.environ.get("UNFORTUNATELY_DIR") and os.path.isdir(m)]
        self.linkedin_dirs = [self.linkedin_dir] + [m for m in [USUAL / "linkedin"] if m != self.linkedin_dir and not os.environ.get("UNFORTUNATELY_DIR") and os.path.isdir(m)]
        self.letters, self.table, self.gmail = self.dir / "letters.json", self.dir / "applications.csv", self.dir / "gmail.json"
        self.linkedin_path = self.dir / "linkedin.json"
        self.linkedin_raw_path = self.dir / "linkedin_raw.json"
        self.dedup_report = self.dir / "dedup_report.json"
        self.data, self.page = self.dir / "data.json", self.dir / f"unfortunately-{year}.html"

    def _period(self):
        return (
            datetime(self.year - 1, 12, 1, tzinfo=timezone.utc),
            datetime(self.year + 1, 1, 2, tzinfo=timezone.utc),
        )

    def start(self):
        self.mail.mkdir(parents=True, exist_ok=True)
        self.linkedin_dir.mkdir(parents=True, exist_ok=True)
        self.dir.mkdir(exist_ok=True)
        keep_out(self.home)
        here = [f for m in self.mails for f in sorted(m.iterdir()) if not f.name.startswith(".")]
        li_files = [f for m in self.linkedin_dirs for f in sorted(m.iterdir()) if not f.name.startswith(".")]
        langs = sorted({"en", *(f.stem for d in self.langs if d.exists() for f in d.glob("*.json"))})
        li_data = load(self.linkedin_path, None)
        print(f"year: {self.year}")
        print("everything is kept in:", self.home)
        if self.home != USUAL and not os.environ.get("UNFORTUNATELY_DIR"):
            print(f"  not in {USUAL}: no permission to write there, or the work was begun here. Tell the person where it is, and run every command from {Path.cwd()}")
            if os.path.isfile(USUAL / str(self.year) / "applications.csv"):
                print(f"  there is earlier work in {USUAL / str(self.year)}: ask whether to continue it, then copy it here")
        print("exported mail goes to:", self.mail)
        print("there now:", ", ".join(f"{f.name if f.parent == self.mail else f} ({size(f)})" for f in here) or "nothing")
        print("letters read:", len(load(self.letters, [])) or "not yet")
        print("linkedin export folder:", self.linkedin_dir, f"({', '.join(f.name for f in li_files) or 'empty'})")
        if li_data:
            s = li_data.get("summary") or {}
            print(f"linkedin collected: {s.get('job_threads', 0)} job threads, {s.get('applications', 0)} applications")
        else:
            print("linkedin collected: not yet")
        print("table of applications:", self.table, "" if self.table.exists() else "(not yet)")
        print("page:", self.page, "" if self.page.exists() else "(not yet)")
        print("page texts are ready in:", ", ".join(langs))

    def _run_dedup(self, job, refresh_backup=False):
        if not self.linkedin_path.exists():
            return job, None
        col = LinkedInCollection.load(self.linkedin_path)
        kept, result = deduplicate_letters_list(job, col)
        backup = self.dir / "letters_before_dedup.json"
        if refresh_backup or not backup.exists():
            save(backup, job)
        save(self.dedup_report, result.to_dict())
        return kept, result

    def read(self, words, senders, no_dedup=False):
        since, until = self._period()
        job, alerts, other, files = letters.read(self.mails, since, until, words, senders)
        print("\n".join(files))
        if not files:
            raise page.Wrong(f"No mail in {self.mail}")
        if no_dedup:
            dedup = None
            print("Deferred dedup (--no-dedup); run 'wrap.py linkedin dedup' once all sources finish.")
        else:
            job, dedup = self._run_dedup(job, refresh_backup=True)
        save(self.letters, job)
        months = Counter(letters.local(m["date"]).strftime("%Y-%m") for m in job)
        print(f"\nABOUT APPLICATIONS: {len(job)}, numbered 1 to {len(job)}. Look through them with: show 1 40")
        if dedup and dedup.removed_emails:
            print(f"DEDUPLICATED AGAINST LINKEDIN: removed {len(dedup.removed_emails)} duplicate letters (report: {self.dedup_report})")
        print("  by month:", ", ".join(f"{k} {n}" for k, n in sorted(months.items())))
        print(f"SKIPPED: {len(alerts)} job alerts and digests, {len(other)} letters about something else")
        rest = {}
        for m in other:
            rest.setdefault(letters.host_of(m["addr"]), []).append(m["subj"])
        print("  who sent the rest; if hiring letters are among them, run read again with --words or --from:")
        for host, subjects in sorted(rest.items(), key=lambda r: -len(r[1]))[:40]:
            print(f"  {len(subjects):>4}  {host}: {' / '.join(x[:55] for x in dict.fromkeys(subjects[:3]))}")

    def show(self, first, last):
        found = load(self.letters, [])
        if not found:
            raise page.Wrong("No letters yet, run read first")
        for m in found[max(first, 1) - 1:last or first]:
            print(f"#{m['n']} {letters.local(m['date']):%Y-%m-%d %H:%M} | {m['name']} <{m['addr']}> | {m['subj']}")
            print("   " + (letters.excerpt(m) if last else m["body"]) + "\n")
        if last:
            print(f"shown {first} to {min(last, len(found))} of {len(found)}")

    def linkedin(self, action, path=None, profile_name="", first=1, last=None, no_dedup=False):
        since, until = self._period()
        if action == "status":
            print("data:", self.linkedin_path, "(exists)" if self.linkedin_path.exists() else "(missing)")
            print("raw browser json:", self.linkedin_raw_path, "(exists)" if self.linkedin_raw_path.exists() else "(missing)")
            if self.linkedin_path.exists():
                col = LinkedInCollection.load(self.linkedin_path)
                print(json.dumps(col.summary, ensure_ascii=False, indent=2))
            return

        if action == "ingest":
            src = Path(path).expanduser() if path else self.linkedin_raw_path
            if not src.exists():
                raise page.Wrong(f"No browser LinkedIn JSON at {src}. Collect messages in the built-in browser first.")
            col = ingest_browser_json(src, period_start=since, period_end=until, profile_name=profile_name)
            classify_and_summarize(col, now=datetime.now(timezone.utc))
            col.save(self.linkedin_path)
            print(f"LinkedIn ingested from browser JSON: {self.linkedin_path}")
            print(json.dumps(col.summary, ensure_ascii=False, indent=2))
            if no_dedup:
                print("Deferred dedup (--no-dedup); run 'wrap.py linkedin dedup' once all sources finish.")
            elif self.letters.exists():
                self.linkedin("dedup")
            return

        if action == "import":
            if path:
                src = Path(path).expanduser()
            else:
                src = next(
                    (d for d in self.linkedin_dirs if any(not f.name.startswith(".") for f in d.iterdir())),
                    self.linkedin_dir,
                )
            col = import_linkedin_export(src, period_start=since, period_end=until, profile_name=profile_name)
            classify_and_summarize(col, now=datetime.now(timezone.utc))
            col.save(self.linkedin_path)
            print(f"LinkedIn imported from export: {self.linkedin_path}")
            print(json.dumps(col.summary, ensure_ascii=False, indent=2))
            if no_dedup:
                print("Deferred dedup (--no-dedup); run 'wrap.py linkedin dedup' once all sources finish.")
            elif self.letters.exists():
                self.linkedin("dedup")
            return

        if action == "dedup":
            if not self.linkedin_path.exists():
                raise page.Wrong("No LinkedIn data yet, run: wrap.py linkedin ingest or import")
            if not self.letters.exists():
                print("No letters.json yet — deduplication will run automatically after read.")
                return
            raw_letters = load(self.letters, [])
            kept, result = self._run_dedup(raw_letters)
            save(self.letters, kept)
            print(f"Deduplicated letters against LinkedIn: kept {len(kept)}, removed {len(result.removed_emails)} duplicates.")
            print(f"Report: {self.dedup_report}")
            return

        if action == "show":
            if not self.linkedin_path.exists():
                raise page.Wrong("No LinkedIn data yet, run: wrap.py linkedin ingest or import")
            items = facts.linkedin_items(load(self.linkedin_path, {}))
            ordered = [items[k] for k in sorted(items)]
            if not ordered:
                print("No job-related LinkedIn items found.")
                return
            end = last or (first + 39 if last is None and first == 1 else first)
            for item in ordered[max(first, 1) - 1:end]:
                stamp = item["date"][:16].replace("T", " ") if item["date"] else "no date"
                tag = "InMail" if item["is_inmail"] else ("EasyApply" if item["is_easy_apply"] else item["kind"])
                print(f"L#{item['n']} {stamp} | [{tag}/{item['event_type']}] {item['company']} | {item['who']}")
                snippet = re.sub(r"\s+", " ", item["body"])
                print("   " + (snippet[:360] + ("…" if len(snippet) > 360 else "") if last or end > first else item["body"]) + "\n")
            print(f"shown L#{first} to L#{min(end, len(ordered))} of {len(ordered)}")
            return

    def rows(self):
        if not self.table.exists():
            raise page.Wrong(f"No table yet. Write {self.table} with the columns {','.join(facts.COLUMNS)}")
        known = {m["n"]: m for m in load(self.letters, [])}
        li_items = facts.linkedin_items(load(self.linkedin_path, None))
        return (*facts.table(self.table, known, self.year, datetime.now().astimezone(), li_items), known)

    def count(self, phrases, lang):
        rows, problems, known = self.rows()
        if problems:
            raise page.Wrong("Fix these lines in applications.csv:\n  " + "\n  ".join(problems))
        if not rows:
            raise page.Wrong("The table is empty")
        li_data = load(self.linkedin_path, None)
        dedup_rep = load(self.dedup_report, None)
        numbers, report, timed, top, li_block = facts.count(
            rows, known, load(self.gmail, {}), self.year, phrases, li_data=li_data, dedup_report=dedup_rep
        )
        print(report)
        data = load(self.data, None)
        if data:
            data.update(numbers, lang=lang or data.get("lang") or "en")
            if li_block:
                existing = data.get("linkedin") or {}
                merged_li = {**li_block}
                for k in ("quote", "note"):
                    if existing.get(k) and "TODO" not in str(existing.get(k)):
                        merged_li[k] = existing[k]
                data["linkedin"] = merged_li
            print(f"\nUpdated the totals in {self.data}. Top, fastest, longest and jokes are as they were: check them against the report")
        else:
            data = facts.draft(numbers, timed, top, self.year, lang or "en", li_block=li_block)
            print(f"\nDraft: {self.data}. Replace every TODO")
        save(self.data, data)

    def texts(self, lang):
        if found := page.find_lang(lang, self.langs) or lang.split("-")[0] == "en":
            return print(f"Already there: {found if found is not True else 'English is built in'}")
        out = self.langs[0] / f"{lang}.json"
        save(out, {**page.english(), "lang": lang})
        print(f"Translate the values in {out}. Keep the keys and everything in {{braces}}; plural forms are the ones the language has: one, two, few, many, other")

    def build(self):
        if not self.data.exists():
            raise page.Wrong("No data.json yet, run count first")
        names = {r["company"] for r in self.rows()[0]} if self.table.exists() else ()
        for line in page.build(load(self.data, {}), self.page, self.langs, names):
            print("Look at", line)
        print(f"Page: {self.page}")

    def demo(self, lang):
        out = self.home / "demo.html"
        made_up = page.SKILL / "demo" / f"{lang}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        if made_up.exists():
            page.build(load(made_up, {}), out, self.langs)
        else:
            out.write_text(page.template(), encoding="utf-8")
        print(f"Demo: {out}")

    def open(self, what):
        show_to_person({
            "mail": self.mail, "linkedin": self.linkedin_dir, "page": self.page,
            "table": self.table, "demo": self.home / "demo.html",
        }[what])


def main():
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument("--year", type=int, default=default_year())
    sub = top.add_subparsers(dest="do", required=True)
    sub.add_parser("start")
    p = sub.add_parser("read")
    split = lambda s: [w.strip() for w in s.split(",") if w.strip()]
    p.add_argument("--words", type=split, default=[])
    p.add_argument("--from", dest="senders", type=split, default=[])
    p.add_argument("--no-dedup", action="store_true", default=False)
    p = sub.add_parser("show")
    p.add_argument("first", type=int)
    p.add_argument("last", type=int, nargs="?")
    p = sub.add_parser("linkedin")
    p.add_argument("action", choices=["status", "ingest", "import", "show", "dedup"])
    p.add_argument("path", nargs="?", default=None)
    p.add_argument("--profile-name", default="")
    p.add_argument("--first", type=int, default=1)
    p.add_argument("--last", type=int, default=None)
    p.add_argument("--no-dedup", action="store_true", default=False)
    p = sub.add_parser("count")
    p.add_argument("--phrase", dest="phrases", action="append", default=[])
    p.add_argument("--lang")
    sub.add_parser("texts").add_argument("lang")
    sub.add_parser("build")
    sub.add_parser("demo").add_argument("lang", nargs="?", default="en")
    sub.add_parser("open").add_argument("what", choices=["mail", "linkedin", "page", "table", "demo"])
    args = vars(top.parse_args())
    year, do = args.pop("year"), args.pop("do")
    try:
        getattr(Work(year, workplace()), do)(**args)
    except page.Wrong as e:
        sys.exit(str(e))
    except PermissionError as e:
        sys.exit(f"No permission to write to {e.filename}. Ask the person to allow it, or choose another folder")
    except re.error as e:
        sys.exit(f"Broken pattern in --phrase: {e}")
    except json.JSONDecodeError as e:
        sys.exit(f"Broken JSON: {e}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles
    main()
