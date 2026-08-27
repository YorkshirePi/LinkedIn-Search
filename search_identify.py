#!/usr/bin/env python3
"""
search_identify.py
==================

Find public social-media posts (LinkedIn first, plus other sites) that mention
the Varian / Siemens Healthineers "Identify" SGRT system in the context of
interoperability / interface / beam hold / integration with the Halcyon or
Ethos linac.

WHY THIS IS BUILT THE WAY IT IS
-------------------------------
LinkedIn has no public API for searching posts, and automated scraping of
LinkedIn violates its Terms of Service, is actively blocked, and can get an
account permanently banned. This tool therefore does NOT scrape LinkedIn.
Instead it queries *public* content through a real search API (Google
Programmable Search / SerpAPI), which is allowed and reliable, and it also has
an offline mode that just builds the search URLs for you to click.

BACKENDS
--------
  google  : Google Programmable Search (Custom Search JSON API). Free tier of
            ~100 queries/day. Needs GOOGLE_API_KEY and GOOGLE_CSE_ID.
  serpapi : SerpAPI (paid, handles Google results for you). Needs SERPAPI_KEY.
  links   : No API key. Prints/writes ready-to-click Google + LinkedIn search
            URLs and boolean strings for manual searching.

USAGE
-----
  python search_identify.py --backend links
  python search_identify.py --backend google --out results
  python search_identify.py --backend serpapi --config config.yaml --out results

Credentials are read from the environment or a local .env file (see .env.example).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import itertools
import json
import os
import sys
import time
import urllib.parse
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Iterable

try:
    import yaml
except ImportError:
    sys.exit("Missing dependency 'pyyaml'. Run:  pip install -r requirements.txt")

try:
    import requests
except ImportError:
    sys.exit("Missing dependency 'requests'. Run:  pip install -r requirements.txt")


# --------------------------------------------------------------------------- #
# Small .env loader (avoids a hard dependency on python-dotenv)
# --------------------------------------------------------------------------- #
def load_dotenv(path: str = ".env") -> None:
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


# --------------------------------------------------------------------------- #
# Config + query building
# --------------------------------------------------------------------------- #
@dataclass
class Config:
    employers: list[str]
    product_terms: list[str]
    integration_terms: list[str]
    person_signals: list[str] = field(default_factory=list)
    sites: list[str] = field(default_factory=list)
    pages_per_query: int = 2
    min_score: int = 2

    @classmethod
    def load(cls, path: str) -> "Config":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(**data)


def _or_group(terms: Iterable[str]) -> str:
    """Join terms into a Google/LinkedIn OR clause: (a OR b OR c)."""
    terms = [t for t in terms if t]
    return "(" + " OR ".join(terms) + ")" if len(terms) > 1 else (terms[0] if terms else "")


def build_queries(cfg: Config) -> list[dict]:
    """
    Build the cross product of (employer group) x (each product term) x
    (integration group), optionally scoped to each site. Returns a list of
    dicts: {"query": str, "site": str|None, "product": str}.
    """
    employer_clause = _or_group([f'"{e}"' for e in cfg.employers])
    integration_clause = _or_group(cfg.integration_terms)
    sites = cfg.sites or [None]

    queries: list[dict] = []
    for product, site in itertools.product(cfg.product_terms, sites):
        parts = [employer_clause, product, integration_clause]
        base = " ".join(p for p in parts if p)
        q = f"{base} site:{site}" if site else base
        queries.append({"query": q, "site": site, "product": product})
    return queries


# --------------------------------------------------------------------------- #
# Result model + scoring
# --------------------------------------------------------------------------- #
@dataclass
class Result:
    title: str
    link: str
    snippet: str
    source: str          # backend name
    site: str | None
    query: str
    score: int = 0
    matched_groups: str = ""
    person_hint: bool = False


def _contains_any(text: str, terms: Iterable[str]) -> bool:
    low = text.lower()
    return any(t.lower().strip('"()') in low for t in terms if t)


def score_result(r: Result, cfg: Config) -> None:
    """Score 0-3: how many of the three concept groups appear in title+snippet."""
    text = f"{r.title} {r.snippet}"
    groups = []
    if _contains_any(text, cfg.employers):
        groups.append("employer")
    # product: needs "identify" plus any surface/SGRT hint
    low = text.lower()
    if "identify" in low and _contains_any(text, ["sgrt", "surface", "guidance", "motion"]):
        groups.append("product")
    if _contains_any(text, cfg.integration_terms):
        groups.append("integration")
    r.matched_groups = "+".join(groups)
    r.score = len(groups)
    r.person_hint = _contains_any(text, cfg.person_signals)


# --------------------------------------------------------------------------- #
# Backends
# --------------------------------------------------------------------------- #
def search_google(queries: list[dict], cfg: Config) -> list[Result]:
    api_key = os.environ.get("GOOGLE_API_KEY")
    cse_id = os.environ.get("GOOGLE_CSE_ID")
    if not api_key or not cse_id:
        sys.exit(
            "Backend 'google' needs GOOGLE_API_KEY and GOOGLE_CSE_ID.\n"
            "Create a Programmable Search Engine (https://programmablesearchengine.google.com)\n"
            "and an API key (https://developers.google.com/custom-search/v1/introduction).\n"
            "Put them in .env (see .env.example)."
        )
    endpoint = "https://www.googleapis.com/customsearch/v1"
    results: list[Result] = []
    for i, q in enumerate(queries, 1):
        print(f"[google] ({i}/{len(queries)}) {q['query']}")
        for page in range(cfg.pages_per_query):
            start = 1 + page * 10
            params = {"key": api_key, "cx": cse_id, "q": q["query"], "num": 10, "start": start}
            try:
                resp = requests.get(endpoint, params=params, timeout=30)
            except requests.RequestException as e:
                print(f"    ! network error: {e}", file=sys.stderr)
                break
            if resp.status_code == 429:
                print("    ! rate limited (HTTP 429) — stopping this backend.", file=sys.stderr)
                return results
            if resp.status_code != 200:
                print(f"    ! HTTP {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
                break
            items = resp.json().get("items", [])
            for it in items:
                results.append(Result(
                    title=it.get("title", ""),
                    link=it.get("link", ""),
                    snippet=it.get("snippet", ""),
                    source="google",
                    site=q["site"],
                    query=q["query"],
                ))
            if len(items) < 10:
                break  # no more pages
            time.sleep(0.3)
    return results


def search_serpapi(queries: list[dict], cfg: Config) -> list[Result]:
    api_key = os.environ.get("SERPAPI_KEY")
    if not api_key:
        sys.exit("Backend 'serpapi' needs SERPAPI_KEY in .env (see .env.example).")
    endpoint = "https://serpapi.com/search"
    results: list[Result] = []
    for i, q in enumerate(queries, 1):
        print(f"[serpapi] ({i}/{len(queries)}) {q['query']}")
        for page in range(cfg.pages_per_query):
            params = {
                "engine": "google", "q": q["query"], "api_key": api_key,
                "num": 10, "start": page * 10,
            }
            try:
                resp = requests.get(endpoint, params=params, timeout=45)
            except requests.RequestException as e:
                print(f"    ! network error: {e}", file=sys.stderr)
                break
            if resp.status_code != 200:
                print(f"    ! HTTP {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
                break
            items = resp.json().get("organic_results", [])
            for it in items:
                results.append(Result(
                    title=it.get("title", ""),
                    link=it.get("link", ""),
                    snippet=it.get("snippet", ""),
                    source="serpapi",
                    site=q["site"],
                    query=q["query"],
                ))
            if len(items) < 10:
                break
            time.sleep(0.5)
    return results


def build_links(queries: list[dict], cfg: Config) -> list[dict]:
    """Offline mode: build clickable Google + LinkedIn search URLs."""
    links = []
    for q in queries:
        google_url = "https://www.google.com/search?" + urllib.parse.urlencode({"q": q["query"]})
        # LinkedIn content search uses the raw keywords (drop the site: operator)
        li_keywords = q["query"].split(" site:")[0]
        linkedin_url = ("https://www.linkedin.com/search/results/content/?"
                        + urllib.parse.urlencode({"keywords": li_keywords, "origin": "SWITCH_SEARCH_VERTICAL"}))
        links.append({
            "product": q["product"],
            "site": q["site"],
            "boolean_query": q["query"],
            "google_url": google_url,
            "linkedin_content_url": linkedin_url,
        })
    return links


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def dedupe(results: list[Result]) -> list[Result]:
    seen, out = set(), []
    for r in results:
        if r.link and r.link not in seen:
            seen.add(r.link)
            out.append(r)
    return out


def write_outputs(results: list[Result], out_stem: str) -> None:
    json_path = f"{out_stem}.json"
    csv_path = f"{out_stem}.csv"
    Path(json_path).write_text(
        json.dumps([asdict(r) for r in results], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["score", "matched_groups", "person_hint", "title", "link",
                    "snippet", "source", "site", "query"])
        for r in results:
            w.writerow([r.score, r.matched_groups, r.person_hint, r.title, r.link,
                        r.snippet, r.source, r.site, r.query])
    print(f"\nWrote {len(results)} results to:\n  {json_path}\n  {csv_path}")


def write_links(links: list[dict], out_stem: str) -> None:
    json_path = f"{out_stem}_links.json"
    md_path = f"{out_stem}_links.md"
    Path(json_path).write_text(json.dumps(links, indent=2, ensure_ascii=False), encoding="utf-8")

    # LinkedIn content search ignores the site: operator, so many per-site
    # queries collapse to the same LinkedIn URL — dedupe them for a clean list.
    linkedin_seen: dict[str, str] = {}   # url -> product clause
    for l in links:
        linkedin_seen.setdefault(l["linkedin_content_url"], l["product"])

    lines = ["# Manual search links\n",
             "Open these in a browser where you're logged in to LinkedIn / Google.\n",
             "## LinkedIn content searches (one per product clause)\n"]
    for i, (url, product) in enumerate(linkedin_seen.items(), 1):
        lines.append(f"{i}. `{product}` — [LinkedIn search]({url})")
    lines.append("\n## Google searches (one per query / site)\n")
    for i, l in enumerate(links, 1):
        lines.append(f"{i}. `{l['product']}` (site: {l['site']}) — "
                     f"[Google]({l['google_url']})  \n   query: `{l['boolean_query']}`")
    Path(md_path).write_text("\n".join(lines), encoding="utf-8")

    print(f"\nBuilt {len(links)} Google queries and {len(linkedin_seen)} distinct "
          f"LinkedIn searches:\n  {json_path}\n  {md_path}")
    print("\nDistinct LinkedIn searches to try first:")
    for url in linkedin_seen:
        print(f"  - {url}")


# --------------------------------------------------------------------------- #
# State tracking (so a scheduled run reports only NEW hits)
# --------------------------------------------------------------------------- #
def load_state(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {"seen": {}}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        data.setdefault("seen", {})
        return data
    except (json.JSONDecodeError, OSError):
        print(f"    ! could not read state file {path}; starting fresh.", file=sys.stderr)
        return {"seen": {}}


def save_state(path: str, state: dict) -> None:
    Path(path).write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def split_new(results: list[Result], state: dict) -> list[Result]:
    """Return results whose link isn't already in state; record all as seen."""
    seen = state["seen"]
    now = dt.datetime.now().isoformat(timespec="seconds")
    new: list[Result] = []
    for r in results:
        if r.link not in seen:
            new.append(r)
        seen[r.link] = seen.get(r.link, now)  # keep first-seen timestamp
    return new


# --------------------------------------------------------------------------- #
# Email delivery
# --------------------------------------------------------------------------- #
def _results_html(results: list[Result], title: str) -> str:
    rows = []
    for r in results:
        rows.append(
            "<tr>"
            f"<td style='text-align:center'>{r.score}</td>"
            f"<td>{r.matched_groups}</td>"
            f"<td><a href='{r.link}'>{(r.title or r.link)[:120]}</a>"
            f"<div style='color:#555;font-size:12px'>{r.snippet[:200]}</div></td>"
            f"<td>{r.site or ''}</td>"
            "</tr>"
        )
    return (
        f"<h2>{title}</h2>"
        f"<p>{len(results)} new result(s).</p>"
        "<table border='1' cellpadding='6' cellspacing='0' "
        "style='border-collapse:collapse;font-family:sans-serif;font-size:14px'>"
        "<tr><th>Score</th><th>Matched</th><th>Result</th><th>Site</th></tr>"
        + "".join(rows) + "</table>"
    )


def _results_text(results: list[Result], title: str) -> str:
    lines = [title, f"{len(results)} new result(s).", ""]
    for r in results:
        lines += [f"[{r.score}] {r.title}", f"    {r.link}",
                  f"    {r.matched_groups} | {r.site or ''}", ""]
    return "\n".join(lines)


def send_email(results: list[Result], subject: str) -> bool:
    """Send new results via SMTP. Returns True on success. Config from env."""
    import smtplib
    from email.message import EmailMessage

    host = os.environ.get("SMTP_HOST")
    to_addr = os.environ.get("EMAIL_TO")
    from_addr = os.environ.get("EMAIL_FROM") or os.environ.get("SMTP_USER")
    if not host or not to_addr or not from_addr:
        print("    ! email skipped: set SMTP_HOST, EMAIL_TO and EMAIL_FROM/SMTP_USER "
              "in .env (see .env.example).", file=sys.stderr)
        return False

    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASSWORD")
    use_starttls = os.environ.get("SMTP_STARTTLS", "true").lower() != "false"
    use_ssl = os.environ.get("SMTP_SSL", "false").lower() == "true"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(_results_text(results, subject))
    msg.add_alternative(_results_html(results, subject), subtype="html")

    try:
        if use_ssl:
            server = smtplib.SMTP_SSL(host, port, timeout=30)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
        with server:
            if use_starttls and not use_ssl:
                server.starttls()
            if user and password:
                server.login(user, password)
            server.send_message(msg)
    except Exception as e:  # noqa: BLE001 - report any SMTP/network failure
        print(f"    ! email failed: {e}", file=sys.stderr)
        return False
    print(f"    Emailed {len(results)} new result(s) to {to_addr}.")
    return True


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", choices=["google", "serpapi", "links"], default="links",
                    help="Search backend (default: links = no API key needed).")
    ap.add_argument("--config", default="config.yaml", help="Path to config.yaml.")
    ap.add_argument("--out", default="results", help="Output file stem (default: results).")
    ap.add_argument("--min-score", type=int, default=None,
                    help="Override min_score from config (0-3).")
    ap.add_argument("--env", default=".env", help="Path to .env file.")
    ap.add_argument("--state", default=None,
                    help="Path to a state file. When set, only results not seen in a "
                         "previous run are reported (used by the weekly scheduled run).")
    ap.add_argument("--email", action="store_true",
                    help="Email the new results via SMTP (config in .env). "
                         "Only sends when there is at least one new result.")
    args = ap.parse_args()

    load_dotenv(args.env)
    cfg = Config.load(args.config)
    if args.min_score is not None:
        cfg.min_score = args.min_score

    queries = build_queries(cfg)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_stem = f"{args.out}_{stamp}"
    print(f"Built {len(queries)} boolean queries "
          f"({len(cfg.product_terms)} product terms x {len(cfg.sites) or 1} sites).")

    if args.backend == "links":
        write_links(build_links(queries, cfg), out_stem)
        print("\nNo API key required for this mode. To fetch results automatically,\n"
              "set up the 'google' backend (see README) and re-run with --backend google.")
        return

    if args.backend == "google":
        results = search_google(queries, cfg)
    else:
        results = search_serpapi(queries, cfg)

    for r in results:
        score_result(r, cfg)
    results = [r for r in dedupe(results) if r.score >= cfg.min_score]
    results.sort(key=lambda r: (r.score, r.person_hint), reverse=True)

    # State: narrow to new results and remember what we've seen.
    state = None
    if args.state:
        state = load_state(args.state)
        total = len(results)
        results = split_new(results, state)
        save_state(args.state, state)
        print(f"\n{len(results)} new of {total} matching result(s) "
              f"(state: {args.state}).")

    if not results:
        msg = "No new results this run." if args.state else (
            "No results met the score threshold. Try lowering --min-score, "
            "widening terms in config.yaml, or using --backend links for manual review.")
        print(f"\n{msg}")
        if args.email:
            print("    Email skipped: nothing new to send.")
        return

    write_outputs(results, out_stem)

    if args.email:
        subject = f"[Identify SGRT watch] {len(results)} new post(s) — {dt.date.today()}"
        send_email(results, subject)


if __name__ == "__main__":
    main()
