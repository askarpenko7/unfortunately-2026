# Getting mail from mailboxes and archives

Keep onboarding simple across Windows, macOS, Linux, web, and mobile — do **not** ask the person to install desktop mail apps unless they explicitly ask how to export an unsupported mailbox.

## Option 1 — Archive upload (universal, fastest for most mailboxes)

Works in **Claude, ChatGPT, Gemini (web/mobile/desktop)** and all CLI agents.

- **Web / Mobile Sandbox:** ask the person to attach/upload their archive directly in chat, then copy it into `$UNFORTUNATELY_DIR/mail/`.
- **Local mode:** run `wrap.py open mail` (or show `<work>/mail`) and wait for them to drop files there.
- **Supported formats:** `.mbox` files and folders, `.zip` / `.tgz` archives (Google Takeout, Proton Export, etc. — no need to unpack), `.eml`, `.emlx`.
- **Not supported:** `.pst`, `.ost`, `.olm`, `.msg`.

Only share export steps for the specific mail service the person asks about:

- **Gmail (without connector):** https://takeout.google.com → Deselect all → tick **Mail** (optionally pick a label/folder if they sorted job emails) → Create export → upload the `.zip`.
- **Proton Mail:** use Proton Mail Export Tool (exports `.eml` / `.mbox` locally), zip it if uploading to web chat, and drop into `mail/`.
- **Apple Mail (macOS):** select the mailbox → **Mailbox → Export Mailbox** → drop the `.mbox` (or zipped `.mbox`) into `mail/`.
- **Outlook / Yandex / Mail.ru / Yahoo / iCloud:** save `.eml` files or export via IMAP (Apple Mail on Mac, or Thunderbird with ImportExportTools NG on Windows/Linux) into `.mbox` / `.eml`.

Then run `wrap.py read` (or `wrap.py read --no-dedup` if LinkedIn is still being collected). Check the `SKIPPED` list for real hiring domains and re-run `read` with `--words "..."` or `--from domain.com` if needed.

## Option 2 — Interactive built-in browser (ONLY if you have a live browser tool)

**Skip this option completely if your environment has no interactive browser where the user can log in.**

For mailboxes without fast web self-export (Proton Mail, Yandex, Mail.ru, Yahoo, Outlook.com, iCloud Web), warn upfront that **uploading an archive (Option 1) is much faster** than browser scraping, and that browser collection over a large mailbox can take several minutes.

1. Open the webmail login page in a dedicated browser tab/subagent and pause cleanly for the user to sign in (including 2FA — never enter credentials or bypass challenges yourself).
2. If the service offers one-click export in the browser (e.g. Google Takeout, Fastmail), download the archive into `mail/` and run `wrap.py read`.
3. Otherwise, use fast **Mode 2a** targeted search (never paginate linearly through All Mail):
   - **Proton Mail:** enable **"Search message content"** first (~30–60s local index) for full-body search.
   - Run 4 high-signal core queries covering the review year first (`unfortunately`, `application`, `interview`, `offer`), then fill gaps with ATS domains (`greenhouse`, `lever`, `ashby`, `workable`, `teamtailor`, `workday`, `smartrecruiters`, `personio`, `rippling`, `pinpoint`) and local-language terms (`к сожалению`, `отклик`, `вакансия`, `собеседование`, etc.).
   - Capture obvious confirmation rows (`"Thank you for applying"`, `"Application received"`) directly from list metadata without opening each email.
   - Open full bodies only for rejections, status updates, interviews, offers, or ambiguous rows. Cap retries at 1 per slow thread.
