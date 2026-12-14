# LinkedIn (optional)

LinkedIn captures what email often misses: recruiter outreach, InMails, and Easy Apply submissions. Because LinkedIn also mirrors messages to email (`messages-noreply@linkedin.com`, `jobs-noreply@linkedin.com`), `wrap.py` automatically deduplicates overlapping emails by date, recruiter, and context.

Zero extra packages are needed — everything runs on Python 3.9+ stdlib.

## Option 1 — Official LinkedIn Data Export (works everywhere, private, fast)

Recommended in **Claude, ChatGPT, Gemini (web/mobile)** and any environment without a live interactive browser:

1. Tell the person how to export their LinkedIn data:
   - Open LinkedIn → **Settings & Privacy → Data privacy → Get a copy of your data**
   - Select **Want something in particular?** → tick **Messages** and **Job applications** (or choose the full archive)
   - Request archive and download the `.zip` when LinkedIn emails it (usually takes a few minutes).
2. Receive the archive:
   - **Web / Mobile Sandbox:** ask them to attach the `.zip` (or extracted `messages.csv` / `Job Applications.csv`) in chat, then copy it into `$UNFORTUNATELY_DIR/linkedin/`.
   - **Local mode:** run `wrap.py open linkedin` and wait for them to drop the `.zip` or CSV files into `<work>/linkedin/`.
3. Import and classify:
   ```bash
   wrap.py linkedin import
   ```
   (Pass `--no-dedup` if mail is still being collected, then run `wrap.py linkedin dedup` once all sources finish.)

## Option 2 — Interactive built-in browser (ONLY if you have a live browser tool)

**Skip this option completely if your environment has no interactive browser where the user can log in.**

Warn the person upfront that collecting a full year of LinkedIn threads through the browser can take several minutes.

1. Open `https://www.linkedin.com/messaging/` in a dedicated browser tab/subagent.
2. Pause cleanly if LinkedIn shows login, 2FA, or a security check (never enter credentials or bypass challenges yourself).
3. Once signed in, collect threads from `Dec 1, <year - 1>` through `Jan 2, <year + 1>`:
   - Detect `profile_name` from the nav bar / avatar so incoming vs. outgoing messages are separated accurately.
   - Scroll conversations back to `Dec 1, <year - 1>` and capture `{thread_id, recruiter_name, recruiter_headline, is_inmail, messages: [{sender_name, date_heading, sent_at_raw, subject, body}]}`.
   - Optionally open `https://www.linkedin.com/jobs-tracker/?stage=applied` (or `/my-items/saved-jobs/?cardType=APPLIED`) to capture `{company, job_title, job_url, applied_text, status_text, is_easy_apply}`.
4. Save to `<work>/<year>/linkedin_raw.json` and run:
   ```bash
   wrap.py linkedin ingest
   ```

## Deduplication & adding rows to `applications.csv`

- `wrap.py linkedin dedup` (also run automatically by `read`, `ingest`, and `import`) removes redundant LinkedIn email notifications and overlapping recruiter threads from `letters.json`, writing an audit report to `<work>/<year>/dedup_report.json`.
- Inspect job-related LinkedIn items with `wrap.py linkedin show --first 1 --last 40` (`L#1`, `L#2`, …) and add unique processes to `applications.csv` using `L#5` and `source=linkedin`:

```csv
company,role,applied,answered,result,interviews,letter,source
Acme,Product Designer,L#3,L#3,rejected,1,L#3,linkedin
Beta Labs,Data Analyst,#12,#45,rejected,2,#45,email
```
