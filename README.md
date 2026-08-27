# Identify SGRT — social-post search

A small local tool to find **public** social-media posts (LinkedIn first, plus
X/Twitter, ResearchGate, YouTube, etc.) that match all three of these criteria:

1. Posted by / referring to an employee of **Varian** or **Siemens Healthineers**
2. Referring to the **Identify** SGRT system
3. Referring to **interoperability / the interface / beam hold / integration**
   with the **Halcyon** or **Ethos** linac

It works by combining those three ideas into boolean search queries and running
them through a real search API, then scoring and de-duplicating the results.

---

## ⚠️ Read this first — how it searches, and why

**LinkedIn has no public API for searching posts, and automated scraping of
LinkedIn violates its Terms of Service.** LinkedIn actively blocks scrapers and
bans accounts that do it. So this tool deliberately does **not** scrape
LinkedIn or log in as you.

Instead it finds **public** LinkedIn (and other) content the allowed way —
through a general web-search API (Google Programmable Search or SerpAPI), the
same results you'd get by typing `site:linkedin.com "…"` into Google. That
means:

- It only sees posts that are **publicly indexed**. Posts visible only to
  logged-in users or connections won't appear via the API.
- For the fullest coverage of LinkedIn's own index, use the **`links` mode**
  (below): it builds the search URLs and you run them while logged in to
  LinkedIn in your browser. That's you doing a normal manual search — no ToS
  problem — just faster because the boolean strings are pre-built.

Only use this for legitimate competitive-intelligence / market-monitoring on
**public** posts, and follow each platform's terms.

---

## Setup

```bash
pip install -r requirements.txt
```

(Optional but recommended — use a virtual environment: `python -m venv .venv && source .venv/bin/activate`.)

## Quick start — no API key needed

```bash
python search_identify.py --backend links
```

This writes `results_<timestamp>_links.md` and `.json` containing, for each
query, a ready-to-click **Google** search URL and a **LinkedIn content-search**
URL. Open the LinkedIn ones in a browser where you're logged in.

## Automated results — with a Google API key (recommended)

1. Create a **Programmable Search Engine** set to "Search the entire web":
   https://programmablesearchengine.google.com/ → copy the *Search engine ID*.
2. Create an **API key** and enable the *Custom Search API*:
   https://developers.google.com/custom-search/v1/introduction
3. `cp .env.example .env` and fill in `GOOGLE_API_KEY` and `GOOGLE_CSE_ID`.
4. Run:

```bash
python search_identify.py --backend google --out results
```

Free tier is ~100 queries/day. Each config query may use up to `pages_per_query`
API calls, so keep an eye on the query count printed at startup.

### SerpAPI alternative (paid)

```bash
# put SERPAPI_KEY in .env
python search_identify.py --backend serpapi
```

## Scheduled weekly run (email me only new hits)

The weekly run uses two extra flags on top of the `google` backend:

- `--state seen_state.json` — remembers every result URL it has already
  reported, so each week you only get **new** posts, not the whole list again.
- `--email` — emails those new hits via SMTP (only when there's at least one).

Run it once by hand first to confirm it works:

```bash
# fill in .env: GOOGLE_API_KEY, GOOGLE_CSE_ID, and the SMTP_* / EMAIL_* settings
python search_identify.py --backend google --state seen_state.json --email
```

Then schedule it. Wrapper scripts are included:

**Linux / macOS (cron)** — edit your crontab with `crontab -e` and add (use the
**absolute** path; every Monday 08:00):

```cron
0 8 * * 1  /full/path/to/LinkedIn-Search/weekly_run.sh >> /full/path/to/LinkedIn-Search/weekly.log 2>&1
```

`weekly_run.sh` `cd`s into the project, runs the search with state + email, and
you can uncomment a line in it to activate a virtualenv.

**Windows (Task Scheduler)** — in an Administrator prompt (every Monday 08:00):

```bat
schtasks /Create /TN "IdentifySGRTWatch" /SC WEEKLY /D MON /ST 08:00 ^
    /TR "C:\full\path\to\LinkedIn-Search\weekly_run.bat"
```

Email tips:
- For **Gmail** you must use an *App password*
  (https://myaccount.google.com/apppasswords), not your normal password, and
  keep `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`.
- For an SSL-only server (port 465) set `SMTP_STARTTLS=false` and `SMTP_SSL=true`.
- The email has a scored table of new posts with clickable links; the same
  results are also written to the CSV/JSON files.
- Delete `seen_state.json` to reset and treat everything as new again.

## Output

- `results_<timestamp>.csv` / `.json` — one row per unique result with:
  - `score` (0–3): how many of the three criteria appear in the title/snippet
  - `matched_groups`: e.g. `employer+product+integration`
  - `person_hint`: whether the text looks like a person's post vs. a corporate page
  - `title`, `link`, `snippet`, `source`, `site`, `query`

Results are de-duplicated by URL, filtered to `min_score` (default 2), and
sorted best-first.

## Tuning

Everything is in [`config.yaml`](config.yaml):

- `employers`, `product_terms`, `integration_terms` — the three concept groups
  (terms within a group are OR'd; the groups are AND'd).
- `sites` — which sites to search (empty = whole web).
- `pages_per_query`, `min_score` — depth and strictness.

If you get too few results, lower `min_score` (e.g. `--min-score 1`), remove the
`site:` restriction (empty `sites`), or trim `product_terms` down to the
broadest one. If you get too much noise, raise `min_score` to 3 and drop the
broad `integration_terms` like `interface` / `integration`.

## Notes / limits

- A web search can't verify someone's employer; criterion 1 is matched on the
  company name appearing in the post/profile text and used for ranking. Confirm
  authorship by opening the actual post.
- Post-level date filtering isn't reliable through general search; sort/skim by
  relevance and check dates on the posts themselves.
- Nothing here logs in to any account or stores credentials beyond your local
  `.env` (which is gitignored).
