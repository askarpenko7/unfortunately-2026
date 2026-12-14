"""End-to-end tests for zero-dependency LinkedIn built-in browser ingest, export import, dedup, wrap.py, and 10-card build."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "unfortunately" / "scripts"
WRAP_PY = SCRIPTS / "wrap.py"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from linkedin.browser_ingest import ingest_browser_json, parse_linkedin_fuzzy_date  # noqa: E402
from linkedin.classifier import classify_and_summarize  # noqa: E402
from linkedin.dedup import deduplicate_emails_against_linkedin  # noqa: E402
from linkedin.export_importer import import_linkedin_export  # noqa: E402
from linkedin.models import EmailEvent  # noqa: E402


class TestLinkedInPluginIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 12, 14, 0, 0, tzinfo=timezone.utc)
        self.period_start = datetime(2025, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
        self.period_end = datetime(2027, 1, 2, 0, 0, 0, tzinfo=timezone.utc)

    def test_fuzzy_date_parsing_en_and_ru(self) -> None:
        d1 = parse_linkedin_fuzzy_date("May 14, 2026", now=self.now)
        self.assertEqual((d1.year, d1.month, d1.day), (2026, 5, 14))
        d2 = parse_linkedin_fuzzy_date("14 мая 2026", now=self.now)
        self.assertEqual((d2.year, d2.month, d2.day), (2026, 5, 14))
        d3 = parse_linkedin_fuzzy_date("Applied 2mo ago", now=self.now)
        self.assertEqual((self.now - d3).days, 60)

    def test_export_import_classification_and_dedup(self) -> None:
        messages_csv = (
            "CONVERSATION ID,CONVERSATION TITLE,FROM,SENDER PROFILE URL,TO,DATE,SUBJECT,CONTENT,FOLDER\n"
            "c1,,Anna HR,https://linkedin.com/in/anna,Sam Dev,2026-04-10 10:00:00 UTC,Senior Backend Role at Acme,\"Hi! I came across your profile at Acme. Quick 15-minute chat?\",INBOX\n"
            "c1,,Sam Dev,https://linkedin.com/in/sam,Anna HR,2026-04-10 12:00:00 UTC,,Sure! Here is my resume.,INBOX\n"
            "c2,,Bob Recruiter,https://linkedin.com/in/bob,Sam Dev,2026-05-01 09:00:00 UTC,,\"Unfortunately, we decided to move forward with other candidates at BetaCorp.\",INBOX\n"
            "c3,,Old Friend,https://linkedin.com/in/friend,Sam Dev,2026-06-01 18:00:00 UTC,,\"Hey, want to grab coffee this weekend?\",INBOX\n"
            "c4,,Ancient HR,https://linkedin.com/in/old,Sam Dev,2024-02-01 09:00:00 UTC,,\"Exciting opportunity at OldCo\",INBOX\n"
        )
        jobs_csv = (
            "Application Date,Contact Email,Contact Phone Number,Company Name,Job Title,Job Url,Resume Name,Question And Answers\n"
            "2026-04-08 08:30:00 UTC,sam@example.com,,Acme,Senior Backend Engineer,https://linkedin.com/jobs/view/123,cv.pdf,\n"
        )

        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "export.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("messages.csv", messages_csv)
                zf.writestr("Jobs/Job Applications.csv", jobs_csv)

            col = import_linkedin_export(zpath, self.period_start, self.period_end, profile_name="Sam Dev")
            classify_and_summarize(col, now=self.now)

        self.assertEqual(col.summary["total_threads"], 3)
        self.assertEqual(col.summary["job_threads"], 2)
        self.assertEqual(col.summary["applications"], 1)
        self.assertEqual(col.summary["inmails"], 1)
        self.assertEqual(col.summary["recruiter_ghosted"], 1)
        self.assertEqual(col.summary["rejections"], 1)

        emails = [
            EmailEvent(
                id="e1", sent_at="2026-04-10T10:01:00Z", sender_email="messages-noreply@linkedin.com",
                sender_name="Anna HR via LinkedIn", subject="Anna HR sent you a message",
                body="Hi! I came across your profile at Acme. Quick 15-minute chat?", company="Acme", event_type="outreach",
            ),
            EmailEvent(
                id="e2", sent_at="2026-04-08T08:35:00Z", sender_email="no-reply@greenhouse.io",
                sender_name="Acme Recruiting", subject="Thank you for applying to Senior Backend Engineer at Acme",
                body="We received your application for Senior Backend Engineer.", company="Acme Inc.",
                job_title="Senior Backend Engineer", event_type="application",
            ),
            EmailEvent(
                id="e3", sent_at="2026-05-03T11:00:00Z", sender_email="jobs@betacorp.io",
                sender_name="BetaCorp Talent", subject="Update on your application",
                body="Unfortunately we went with other candidates.", company="BetaCorp", event_type="rejection",
            ),
            EmailEvent(
                id="e4", sent_at="2026-05-03T12:00:00Z", sender_email="hr@gamma.io",
                sender_name="Gamma Recruiting", subject="Interview invitation at Gamma",
                body="We would love to invite you to an interview.", company="Gamma", event_type="interview",
            ),
            EmailEvent(
                id="e5", sent_at="2026-10-15T12:00:00Z", sender_email="jobs@betacorp.io",
                sender_name="BetaCorp Talent", subject="New role at BetaCorp",
                body="Unfortunately we cannot proceed this time either.", company="BetaCorp", event_type="rejection",
            ),
        ]

        dedup = deduplicate_emails_against_linkedin(emails, col)
        self.assertEqual([e.id for e in dedup.removed_emails], ["e1", "e2", "e3"])
        self.assertEqual([e.id for e in dedup.kept_emails], ["e4", "e5"])

    def test_builtin_browser_ingest_dedup_count_and_build_end_to_end(self) -> None:
        """Full zero-dependency flow: .mbox read -> built-in browser JSON ingest -> dedup -> count -> build -> demo."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "unfortunately"
            mail_dir = home / "mail"
            yr = home / "2026"
            mail_dir.mkdir(parents=True)
            yr.mkdir(parents=True)

            # Real .mbox with 1 LinkedIn mirror notification + 1 unique company rejection
            mbox = (
                "From messages-noreply@linkedin.com Fri Apr 10 10:02:00 2026\n"
                "From: Anna HR via LinkedIn <messages-noreply@linkedin.com>\n"
                "To: sam@example.com\n"
                "Date: Fri, 10 Apr 2026 10:02:00 +0000\n"
                "Subject: Anna HR sent you a message about the Senior Engineer role at Acme\n"
                "Message-ID: <li-mirror-1@linkedin.com>\n"
                "\n"
                "Hi! I came across your profile for the position of Senior Engineer at Acme. Quick 15-minute chat?\n"
                "\n"
                "From no-reply@greenhouse.io Mon Jun 01 12:00:00 2026\n"
                "From: Delta Recruiting <no-reply@greenhouse.io>\n"
                "To: sam@example.com\n"
                "Date: Mon, 01 Jun 2026 12:00:00 +0000\n"
                "Subject: Update on your application to Delta\n"
                "Message-ID: <delta-rej-1@greenhouse.io>\n"
                "\n"
                "Unfortunately, we decided to move forward with other candidates.\n"
            )
            (mail_dir / "export.mbox").write_bytes(mbox.encode("utf-8"))

            # Raw JSON saved by the built-in browser pane
            browser_raw = {
                "profile_name": "Sam",
                "threads": [
                    {
                        "thread_id": "t-acme",
                        "recruiter_name": "Anna HR",
                        "recruiter_headline": "Tech Recruiter at Acme",
                        "is_inmail": True,
                        "messages": [
                            {
                                "sender_name": "Anna HR",
                                "sent_at": "2026-04-10T10:00:00Z",
                                "subject": "Senior Engineer at Acme",
                                "body": "Hi! I came across your profile for the position of Senior Engineer at Acme. Quick 15-minute chat?",
                            },
                            {
                                "sender_name": "Sam",
                                "sent_at": "2026-04-10T11:30:00Z",
                                "body": "Sure, happy to chat!",
                            },
                        ],
                    },
                    {
                        "thread_id": "t-beta",
                        "recruiter_name": "Bob HR",
                        "recruiter_headline": "Talent Partner at BetaCorp",
                        "is_inmail": False,
                        "messages": [
                            {
                                "sender_name": "Bob HR",
                                "date_heading": "1 мая 2026",
                                "body": "Unfortunately, we decided to move forward with other candidates at BetaCorp.",
                            }
                        ],
                    },
                ],
                "applications": [
                    {
                        "company": "Acme",
                        "job_title": "Senior Engineer",
                        "applied_text": "Apr 8, 2026",
                        "status_text": "Application viewed",
                        "is_easy_apply": True,
                    }
                ],
            }
            (yr / "linkedin_raw.json").write_text(json.dumps(browser_raw, ensure_ascii=False, indent=2), encoding="utf-8")

            env = {**os.environ, "UNFORTUNATELY_DIR": str(home), "UNFORTUNATELY_NO_OPEN": "1"}

            # 1. Read mail export
            r_read = subprocess.run(
                [sys.executable, str(WRAP_PY), "--year", "2026", "read"],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertIn("ABOUT APPLICATIONS: 2", r_read.stdout)

            # 2. Ingest built-in browser JSON (automatically runs dedup against letters.json!)
            r_ingest = subprocess.run(
                [sys.executable, str(WRAP_PY), "--year", "2026", "linkedin", "ingest"],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertIn("Deduplicated letters against LinkedIn: kept 1, removed 1 duplicates", r_ingest.stdout)

            # 3. Inspect job-related LinkedIn items via wrap.py linkedin show
            r_show = subprocess.run(
                [sys.executable, str(WRAP_PY), "--year", "2026", "linkedin", "show"],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertIn("L#1", r_show.stdout)
            self.assertIn("BetaCorp", r_show.stdout)

            # 4. Fill applications.csv with email (#1) + LinkedIn (L#1, L#3) and run count + build
            (yr / "applications.csv").write_text(
                "company,applied,answered,result,interviews,letter,source\n"
                "Delta,2026-06-01T10:00Z,#1,rejected,,#1,email\n"
                "Acme,L#1,,silent,,,linkedin\n"
                "BetaCorp,2026-04-28T09:00Z,L#3,rejected,,L#3,linkedin\n",
                encoding="utf-8",
            )
            r_count = subprocess.run(
                [sys.executable, str(WRAP_PY), "--year", "2026", "count", "--lang", "ru"],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(r_count.returncode, 0, msg=r_count.stdout + r_count.stderr)
            self.assertIn("LINKEDIN", r_count.stdout)
            self.assertIn("by channel: email 1, LinkedIn 2", r_count.stdout)

            data = json.loads((yr / "data.json").read_text(encoding="utf-8"))
            self.assertEqual(data["applied"], 3)
            self.assertEqual(data["linkedin"]["deduped"], 1)

            data.update({
                "name": "Сэм",
                "track": {"lines": ["«К сожалению,", "мы решили", "с другими»"], "plays": 2, "note": None},
                "topNote": None,
                "fastest": {"id": data["fastest"]["id"], "value": "2 ч", "note": "утром"},
                "longest": {"id": data["longest"]["id"], "value": "3 дня", "note": "быстро"},
                "archetype": ["Вечный", "кандидат"],
                "translate": [["Сильный кандидат", "Но", 1], ["Нелёгкое решение", "2 часа", 1], ["В базе", "2019", 1]],
                "ghostNote": None,
                "series": None,
                "bingo": [["К сожалению", 1], ["Конкурс", 0], ["На связи", 0], ["Имя", 0], ["Причина", 0], ["Пауза", 0], ["Воскресенье", 0], ["Опыт", 0], ["Голосом", 0]],
            })
            data["linkedin"]["quote"] = "«Наткнулась на профиль»"
            data["linkedin"]["note"] = "И всё равно анкета на сайте"
            for _, name in data["companies"].items():
                self.assertIsInstance(name, str)
                self.assertTrue(name.strip())
            (yr / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

            r_build = subprocess.run(
                [sys.executable, str(WRAP_PY), "--year", "2026", "build"],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(r_build.returncode, 0, msg=r_build.stdout + r_build.stderr)
            built = (yr / "unfortunately-2026.html").read_text(encoding="utf-8")
            self.assertIn("id: 'linkedin'", built)
            self.assertIn("Через LinkedIn", built)

            subprocess.run([sys.executable, str(WRAP_PY), "demo", "ru"], env=env, check=True, capture_output=True)
            self.assertIn("Наткнулась на ваш профиль", (home / "demo.html").read_text(encoding="utf-8"))

    def test_parallel_no_dedup_staging_and_barrier_dedup(self) -> None:
        """Concurrent mail read --no-dedup + linkedin ingest --no-dedup defer dedup until single barrier."""
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "unfortunately"
            mail_dir = home / "mail"
            yr = home / "2026"
            mail_dir.mkdir(parents=True)
            yr.mkdir(parents=True)

            mbox = (
                "From messages-noreply@linkedin.com Fri Apr 10 10:02:00 2026\n"
                "From: Anna HR via LinkedIn <messages-noreply@linkedin.com>\n"
                "To: sam@example.com\n"
                "Date: Fri, 10 Apr 2026 10:02:00 +0000\n"
                "Subject: Anna HR sent you a message about the Senior Engineer role at Acme\n"
                "Message-ID: <li-mirror-1@linkedin.com>\n"
                "\n"
                "Hi! I came across your profile for the position of Senior Engineer at Acme. Quick 15-minute chat?\n"
                "\n"
                "From no-reply@greenhouse.io Mon Jun 01 12:00:00 2026\n"
                "From: Delta Recruiting <no-reply@greenhouse.io>\n"
                "To: sam@example.com\n"
                "Date: Mon, 01 Jun 2026 12:00:00 +0000\n"
                "Subject: Update on your application to Delta\n"
                "Message-ID: <delta-rej-1@greenhouse.io>\n"
                "\n"
                "Unfortunately, we decided to move forward with other candidates.\n"
            )
            (mail_dir / "export.mbox").write_bytes(mbox.encode("utf-8"))

            browser_raw = {
                "profile_name": "Sam",
                "threads": [
                    {
                        "thread_id": "t-acme",
                        "recruiter_name": "Anna HR",
                        "recruiter_headline": "Tech Recruiter at Acme",
                        "is_inmail": True,
                        "messages": [
                            {
                                "sender_name": "Anna HR",
                                "sent_at": "2026-04-10T10:00:00Z",
                                "subject": "Senior Engineer at Acme",
                                "body": "Hi! I came across your profile for the position of Senior Engineer at Acme. Quick 15-minute chat?",
                            },
                        ],
                    }
                ],
                "applications": [],
            }
            (yr / "linkedin_raw.json").write_text(json.dumps(browser_raw, ensure_ascii=False, indent=2), encoding="utf-8")
            env = {**os.environ, "UNFORTUNATELY_DIR": str(home), "UNFORTUNATELY_NO_OPEN": "1"}

            def run_cmd(args: list[str]) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    [sys.executable, str(WRAP_PY), "--year", "2026", *args],
                    env=env, capture_output=True, text=True,
                )

            with ThreadPoolExecutor(max_workers=2) as pool:
                f_read = pool.submit(run_cmd, ["read", "--no-dedup"])
                f_ingest = pool.submit(run_cmd, ["linkedin", "ingest", "--no-dedup"])
                r_read = f_read.result()
                r_ingest = f_ingest.result()

            self.assertEqual(r_read.returncode, 0, msg=r_read.stdout + r_read.stderr)
            self.assertEqual(r_ingest.returncode, 0, msg=r_ingest.stdout + r_ingest.stderr)
            self.assertIn("Deferred dedup (--no-dedup)", r_read.stdout)
            self.assertFalse((yr / "dedup_report.json").exists())

            staged_letters = json.loads((yr / "letters.json").read_text(encoding="utf-8"))
            self.assertEqual(len(staged_letters), 2)
            staged_li = json.loads((yr / "linkedin.json").read_text(encoding="utf-8"))
            self.assertEqual(staged_li["summary"]["job_threads"], 1)

            r_dedup = run_cmd(["linkedin", "dedup"])
            self.assertEqual(r_dedup.returncode, 0, msg=r_dedup.stdout + r_dedup.stderr)
            report = json.loads((yr / "dedup_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["removed_email_count"], 1)
            self.assertEqual(len(json.loads((yr / "letters.json").read_text(encoding="utf-8"))), 1)


if __name__ == "__main__":
    unittest.main()
