# Unfortunately, 2026

**Your year of job rejections as a set of stories worth posting.**

You sent hundreds of applications. They sent “unfortunately”. Your AI assistant reads those letters and turns them into up to ten bright cards: the song of the year, the company that refused you five times, a dictionary of recruiter speak, rejection bingo and a receipt for the whole season.

![Nine cards made from fictional data](all-cards.png)

<sub>Sam and all the companies here are made up.</sub>

## Install

**Claude Code, Codex, Cursor and other coding agents** ([skills.sh](https://skills.sh), needs Node.js):

```
npx skills add askarpenko7/unfortunately-2026
```

**Claude Code as a plugin:**

```
/plugin marketplace add askarpenko7/unfortunately-2026
/plugin install unfortunately@unfortunately
```

**Codex as a plugin:**

```
codex plugin marketplace add askarpenko7/unfortunately-2026
codex plugin add unfortunately@unfortunately
```

**The Claude app or claude.ai:** download `unfortunately.zip` from [Releases](https://github.com/askarpenko7/unfortunately-2026/releases/latest), open Customize, Skills, choose Add and upload the file. Code execution must be on.

**Gemini:** see [`gemini/GEM_INSTRUCTIONS.md`](gemini/GEM_INSTRUCTIONS.md) for a Gem. It works without the scripts, so the cards are simpler.

Then write in a chat: “make my Unfortunately 2026” or “sum up my job search year”.

## What happens next

1. **The assistant says hello and asks where your history is.** The more letters, the better the stories, so bring every mailbox you applied from.
   - Gmail: through the Gmail connector of your assistant.
   - Other mailboxes (Proton, Outlook, Yandex, iCloud and so on): an exported archive (`.zip`, `.mbox`, `.eml`, `.tgz`). Assistants with a built-in browser can also fetch it after you sign in yourself.
   - LinkedIn (optional): the official LinkedIn Data Export. Letters that repeat LinkedIn messages are counted once.
   - A spreadsheet where you tracked applications (optional).
   - Not sure yet? Ask for the demo.
2. **You pick a language.** English and Russian are built in, the assistant translates the rest on the spot.
3. **It reads and counts.** Every application goes into a table you can open and correct.
4. **The stories open in your browser.** Flip through them, switch between four styles, tap a company to turn its name into P★★★★★★★g or hide it completely, save any card as a 1080×1920 picture.
5. **Not funny enough?** Say so. Softer, sharper, another language, one more mailbox.

## Your letters

- The assistant reads your letters as it reads anything you put in a chat, and only those about jobs. The privacy settings of your assistant account apply.
- The mailbox is not touched: nothing is sent, changed or deleted.
- The table and the page stay in the `unfortunately` folder in your home folder. Delete the folder and they are gone. If the assistant may not write there, as Codex by default, the folder appears inside the project you opened.
- The page is one file. The only thing it loads from the internet is fonts from Google Fonts. It sends nothing.
- Company names show by default. Before saving a card with names, the page asks whether to hide them.

## Good to know

- Needs Python 3.9 or newer, nothing else to install. Macs with developer tools and most Linux systems already have it.
- Outlook archives (`.pst`, `.olm`) cannot be read; the assistant will suggest a way around.
- Works for any year: “make it for 2025”.

## For developers

Everything the assistant needs is in [`skills/unfortunately`](skills/unfortunately): the scenario in [`SKILL.md`](skills/unfortunately/SKILL.md), the cards in [`page.html`](skills/unfortunately/page.html), the counting in [`scripts`](skills/unfortunately/scripts). The repository root is also the Claude Code and Codex plugin.

```bash
claude --plugin-dir .                                      # try your changes in Claude Code
python3 skills/unfortunately/scripts/wrap.py demo ru       # page with made-up data
python3 -m unittest tests.test_linkedin                    # tests
python3 tools/build_zip.py                                 # dist/unfortunately.zip for the Claude app
```

To add a built-in language: `wrap.py texts de`, translate the file it creates and put it into `skills/unfortunately/lang/`.

## License

[MIT](LICENSE)
