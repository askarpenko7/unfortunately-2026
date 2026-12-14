# Searching Gmail (via connector, extension, or CLI)

Use Gmail tools strictly **read-only** — search and read messages only, never send, draft, trash, label, or modify anything.

Search returns threads, often paginated: go through all pages. Fetch lightweight metadata (subject, sender, date) first, and open full thread bodies only when you need the decision, exact timestamp, interview count, or rejection quote.

Limit every search to the review year. For 2026: `after:2025/12/31 before:2027/1/1`. Early January rejections often answer late-December applications from the prior year — check when the application was sent.

Run multiple queries (each catches things others miss) and track thread IDs already seen:

1. **ATS & hiring platforms:** `from:(greenhouse.io OR greenhouse-mail.io OR lever.co OR ashbyhq.com OR workablemail.com OR smartrecruiters.com OR teamtailor-mail.com OR myworkday.com OR recruitee.com OR personio.de)` plus regional job boards (`hh.ru`, `infojobs.net`, `stepstone`, etc.).
2. **Applications:** `"thank you for applying"`, `"your application"`, `"application received"`, `"application was sent"`.
3. **Rejections:** `unfortunately`, `"other candidates"`, `"not to move forward"`, `"not be moving forward"`, `"after careful"`.
4. **Interviews:** `interview`, `invitation`, `"next steps"`, `"take-home"`.
5. **Offers:** `"pleased to offer"`, `"offer letter"`.
6. **Other languages:** repeat queries 2–5 in every language the person applied in (e.g. `отклик`, `вакансия`, `"к сожалению"`, `собеседование`, `оффер`).
7. **By company:** for applications with no decision found, search `from:company.com` — rejections often have generic subjects like `"Update"`.

Skip LinkedIn mirror notifications (`messages-noreply@linkedin.com`, `jobs-noreply@linkedin.com`, `inmail-hit-reply@linkedin.com`) if LinkedIn is also being imported. Count forwarded duplicates once.

## Phrases and no-reply letters

Emails read via a Gmail connector do not go into `letters.json`, so pass phrase matches and no-reply count to `wrap.py count` via `<work>/<year>/gmail.json`:

```json
{
  "noreply": 87,
  "phrases": {
    "unfortunately": ["1234567890abcdef", "234567890abcdef1"],
    "impressed": ["34567890abcdef12"]
  }
}
```

- `phrases`: thread IDs returned when searching each phrase (the script filters to rows marked `rejected` in `applications.csv`). Use the phrase labels from `wrap.py count` so Gmail and exported mail add up cleanly.
- `noreply`: total hiring-related emails sent from `no-reply@` / `noreply@` addresses (job emails only, not shopping receipts or newsletters).
