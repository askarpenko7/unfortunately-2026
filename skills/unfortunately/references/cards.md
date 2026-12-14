# What goes on the cards

`wrap.py count` writes the verified numbers into `data.json`. You fill in every field marked `TODO`.

## Rules for every joke

- **Only true things.** Every number, quote, and date must come from the actual letters, LinkedIn messages, or tracker. If there is nothing true to say, put `null` into an optional field or whole card instead of inventing.
- **Punch at the process, never the person.** Joke about companies, ATS clichés, and hiring marathons — never about the person's skills, age, or any living recruiter. Recruiter names never appear on cards.
- **Company names live ONLY in `companies`.** The Hide button masks entries in `companies`. A company name typed inside a joke stays visible on exported screenshots.
- **Write natively in the story language, do not translate word-for-word.** Use natural idioms; in gendered languages avoid forms that assume the person's gender.
- **Keep it punchy.** Cards are read in 3 seconds. `wrap.py build` warns when any line gets too long and shrinks.

## Fields

| Field | Card | What to write |
|---|---|---|
| `lang` | all | Language code of the stories: `en`, `ru`, `es`, `pt-BR`, etc. Set by `count --lang` |
| `theme` | all | Optional default visual theme: `"classic"`, `"swiss"`, `"avantgarde"`, or `"careerboy"`. Omit to pick randomly (the user can also switch themes anytime via the **Style** button on the page) |
| `name` | Intro | First name, or `""` for anonymous cards |
| `track` | Song of the year | `lines`: the most repeated rejection phrase split into 3 short lines (≤ 30 chars each). `plays`: count of rejections containing it across all languages. `note`: optional punchline (≤ 60 chars). Set `null` to skip the card |
| `translate` | How to speak Recruiter | Exactly 3 rows: `[polite phrase (≤ 40 chars), what it really means (≤ 34 chars), rejection count]`. Lands best with a real fact: `["This was not an easy decision", "It took 4 minutes", 17]` |
| `top` | Artist of the year | Pre-filled: up to 5 `[company_id, rejections]` sorted descending. `topNote`: optional line about #1 (≤ 60 chars) |
| `ghostNote` | Ghosts | Optional: best true story about silence (≤ 60 chars), e.g. silence after a final interview |
| `linkedin` | LinkedIn | Pre-filled when LinkedIn was included (`applied`, `easyApply`, `outreach`, `inmails`, `ghosted`, `deduped`). Fill `quote` (most repeated LinkedIn opener, ≤ 42 chars) and optional `note` (≤ 60 chars). `null` skips the card |
| `series` | Series of the year | Longest or wildest multi-stage process. `days`: days from first to last letter; `episodes`: 3 to 6 rows `[title (≤ 34 chars), date]`; `review`: 3 lines (two-line critic quote + attribution); `finale`: optional. `null` if no process went past one call |
| `bingo` | Rejection bingo | 9 cells `[text (≤ 34 chars), 1 or 0]`: `1` ONLY if confirmed in the data. Leave 1–4 cells as `0`, and arrange the `1`s to form a line of three if honestly possible |
| `fastest`, `longest` | Receipt | `value`: formatted wait in the story language (`"4 min"`, `"187 days"`, `"4 мин"`). `note`: ≤ 20 chars (time or day). `null` skips the line |
| `archetype` | Receipt | Two short lines (≤ 14 chars each): warm, loving summary of who they were this year, e.g. `["Perpetual", "applicant"]` |
| `offerNote` | Receipt | Optional line under offers. If `null`, defaults to "Renewed for next year" (0 offers) or "One is enough" (1 offer) |
| `companies` | 3 cards | `{id: name}` map. Write common brand names without GmbH/Inc/LLC. The page automatically converts `Pixelburg` → `P★★★★★★★g` or hides it completely |

If `series` references a company ID not already in `companies`, add it there.

## Example (fictional data)

```json
"track": {"lines": ["“Unfortunately,", "we’ve decided to move on", "with other candidates”"], "plays": 47, "note": null},
"translate": [
  ["You’re a very strong candidate", "But", 21],
  ["This was not an easy decision", "It took 4 minutes", 17],
  ["We’ll keep your resume on file", "File last opened in 2019", 38]
],
"fastest": {"id": "pixel", "value": "4 min", "note": "at 3:12 am"},
"series": {
  "id": "capy", "days": 71,
  "review": ["“A wasted", "April”", "— your calendar"],
  "episodes": [
    ["Quick 15-minute chat", "Mar 3"],
    ["Take-home for one evening", "Mar 11"],
    ["Technical", "Apr 2"],
    ["One more technical", "Apr 16"],
    ["Meet the team", "Apr 29"],
    ["We went with someone else", "May 13"]
  ],
  "finale": null
},
"companies": {"capy": "CapyBank", "pixel": "Pixelburg"}
```
