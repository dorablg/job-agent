"""Full job descriptions. Some sources (RemJobs, Alignerr) only give a title and a few keywords, so the AI check and
the apply kit were working almost blind. This reads the real posting on the employer's own page: the public API of the
job board when there is one, else the page's JobPosting data, else its visible text.

What counts is what the text says, not how long it is: a short posting is a real posting. Only a job with no text of its
own (an automatic line built from its title and labels) is "title only": it ranks a little lower. Nothing is guessed.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import requests

from .sources import clean

UA = {"User-Agent": "Mozilla/5.0 (compatible; Flous job agent)"}
SHORT = 600           # shorter than this = see if the employer's page says more
MIN_POSTING = 500     # loose page text shorter than this is menus and buttons, not a posting
MIN_OFFICIAL = 80     # a text published as this job's description (job board API or page data) may be this short
AUTO_TEXT = re.compile(r"\(RemJobs: [^)]*\)\. Seniority: ")   # the line sources.remjobs builds from labels
MAX_DESC = 6000       # same cap as dashboard.record
GONE, WRONG = "gone", "wrong job"
ATS_HOST = re.compile(r"(^|\.)(greenhouse\.io|lever\.co|applytojob\.com|breezy\.hr|recruitee\.com)$")
JOB_WORDS = re.compile(r"responsibilit|requirement|qualification|what you('ll| will)? (do|bring|need)|who you are|about the role|"
                       r"about you|your role|experience (in|with)|skills|compensation|missions?\b|profil", re.I)


def _get(url: str, **kw):
    try:
        return requests.get(url, headers=UA, timeout=(8, 15), **kw)
    except requests.RequestException:
        return None


def _json(url: str, **kw):
    r = _get(url, **kw)
    try:
        return r.json() if r is not None and r.ok else None
    except ValueError:
        return None


def _join(*parts) -> str:
    return "\n".join(clean(p) for p in parts if p).strip()


def _greenhouse(token: str, jid: str) -> tuple[str, str]:
    d = _json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs/{jid}") or {}
    return clean(html.unescape(d.get("content") or "")), (d.get("location") or {}).get("name") or ""


def _lever(host: str, token: str, jid: str) -> tuple[str, str]:
    api = "api.eu.lever.co" if ".eu." in host else "api.lever.co"
    d = _json(f"https://{api}/v0/postings/{token}/{jid}") or {}
    lists = [f"{x.get('text', '')}:\n{x.get('content', '')}" for x in d.get("lists") or []]
    return _join(d.get("description") or d.get("descriptionPlain"), *lists, d.get("additional")), \
        (d.get("categories") or {}).get("location") or ""


def _ashby(token: str, jid: str) -> tuple[str, str]:
    d = _json(f"https://api.ashbyhq.com/posting-api/job-board/{token}") or {}
    j = next((x for x in d.get("jobs") or [] if x.get("id") == jid), {})
    more = [x.get("location", "") for x in j.get("secondaryLocations") or [] if isinstance(x, dict)]
    return _join(j.get("descriptionHtml") or j.get("descriptionPlain")), ", ".join(x for x in [j.get("location"), *more] if x)


def _workable(url: str) -> tuple[str, str]:
    m = re.search(r"workable\.com/([\w-]+)/j/([A-Z0-9]+)", url)
    if not m:   # short link: follow it to the one with the company name
        r = _get(url)
        m = re.search(r"workable\.com/([\w-]+)/j/([A-Z0-9]+)", r.url) if r is not None else None
    if not m:
        return "", ""
    d = _json(f"https://apply.workable.com/api/v2/accounts/{m.group(1)}/jobs/{m.group(2)}") or {}
    loc = d.get("location") or {}
    return _join(d.get("description"), d.get("requirements"), d.get("benefits")), \
        ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)


def _smart(token: str, jid: str) -> tuple[str, str]:
    d = _json(f"https://api.smartrecruiters.com/v1/companies/{token}/postings/{jid}") or {}
    sec = ((d.get("jobAd") or {}).get("sections") or {}).values()
    return _join(*[f"{s.get('title', '')}:\n{s.get('text', '')}" for s in sec if isinstance(s, dict)]), \
        (d.get("location") or {}).get("fullLocation") or ""


def _postings(node):
    """Every JobPosting object inside a page's JSON-LD."""
    if isinstance(node, list):
        for x in node:
            yield from _postings(x)
    elif isinstance(node, dict):
        if "JobPosting" in str(node.get("@type", "")):
            yield node
        yield from _postings(node.get("@graph") or [])


def _names(v) -> str:
    items = v if isinstance(v, list) else [v]
    return ", ".join(str(x.get("name") or "") for x in items if isinstance(x, dict) and x.get("name"))


def _same_job(a: str, b: str) -> bool:
    """Loose title match: at least half of the words of the shorter title are in the other one."""
    x, y = (set(re.findall(r"\w+", t.lower())) for t in (a, b))
    return not x or not y or len(x & y) >= 0.5 * min(len(x), len(y))


def from_html(page: str, title: str = "") -> tuple[str, str]:
    """(description, countries the employer accepts applicants from) read from a job page."""
    for raw in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(raw.strip(), strict=False)
        except ValueError:
            continue
        for p in _postings(data):
            text = clean(html.unescape(str(p.get("description") or "")))
            if len(text) >= MIN_OFFICIAL:
                if not _same_job(title, str(p.get("title") or "")):
                    return WRONG, ""
                return text, _names(p.get("applicantLocationRequirements"))
    body = re.sub(r"<(script|style|noscript|svg|header|footer|nav|form)\b.*?</\1>", " ", page, flags=re.S | re.I)
    text = clean(body)
    if title:   # start at the job's title, after the site's menu
        i = text.lower().find(title.lower())
        if i < 0:
            return "", ""   # not this job's page
        text = text[i:]
    if len(text) < MIN_POSTING or len(set(m.group(0).lower() for m in JOB_WORDS.finditer(text))) < 2:
        return "", ""
    return text, ""


def fetch(url: str, title: str = "") -> tuple[str, str]:
    """(full description, location the employer states). ("gone", "") when the employer took the job down."""
    u = urlparse(url)
    host, parts = u.netloc.lower(), [p for p in u.path.split("/") if p]
    got = ("", "")
    try:
        if host.endswith("greenhouse.io") and len(parts) >= 3 and parts[-2] == "jobs":
            got = _greenhouse(parts[0], parts[-1])
        elif host.endswith("lever.co") and len(parts) >= 2:
            got = _lever(host, parts[0], parts[1])
        elif host == "jobs.ashbyhq.com" and len(parts) >= 2:
            got = _ashby(parts[0], parts[1])
        elif host == "apply.workable.com":
            got = _workable(url)
        elif host.endswith("smartrecruiters.com") and len(parts) >= 2:
            got = _smart(parts[0], parts[1].split("-")[0])
        elif parse_qs(u.query).get("gh_jid"):   # Greenhouse job shown inside the company's own site
            name = host.removeprefix("www.").removeprefix("jobs.").removeprefix("careers.").split(".")[0]
            got = _greenhouse(name, parse_qs(u.query)["gh_jid"][0])
    except (AttributeError, TypeError, KeyError):
        got = ("", "")
    if len(got[0]) >= MIN_OFFICIAL:
        return got
    r = _get(url)
    if r is None:
        return "", ""
    if r.status_code == 410 or (r.status_code == 404 and ATS_HOST.search(host)):
        return GONE, ""
    return from_html(r.text[:1_500_000], title) if r.ok else ("", "")


def is_short(r: dict) -> bool:
    """A short text from a job site: worth looking for a fuller one on the employer's page. Never held against the job."""
    return r.get("kind", "job") in ("job", "internship") and not r.get("desc_from") \
        and not str(r.get("source", "")).startswith("Curated") and len(" ".join((r.get("description") or "").split())) < SHORT


def is_thin(r: dict) -> bool:
    """True when the job has no text of its own: nothing, its title again, or the automatic line made from its labels."""
    if not is_short(r):
        return False
    text = " ".join((r.get("description") or "").split())
    for name in (r.get("title"), r.get("company")):
        text = text.replace(" ".join((name or "").split()) or "\0", "")
    return bool(AUTO_TEXT.search(text)) or len(re.findall(r"\w+", text)) < 8


def readable(r: dict) -> bool:
    """The link is the job itself (not a search or a general careers page)."""
    url = r.get("url", "")
    return url.startswith("http") and r.get("link_how", "direct") == "direct" and "remjobs.works" not in url \
        and "google.com/search" not in url


def fill(rows: list[dict], limit: int = 150, recheck_days: int = 5, today: str | None = None, workers: int = 8) -> list[dict]:
    """Replaces short descriptions with the employer's full posting, in place. Returns the rows that gained one.
    Pages that could not be read are tried again after a few days. A job taken down gets closed=True."""
    from .sources import pmap
    today = today or date.today().isoformat()
    redo = (date.fromisoformat(today) - timedelta(days=recheck_days)).isoformat()
    todo = [r for r in rows if is_short(r) and readable(r)
            and (r.get("desc_checked", "") <= redo or r.get("desc_url") != r["url"])][:limit]
    gained = []
    for r, (text, where) in zip(todo, pmap(lambda r: fetch(r["url"], r.get("title", "")), todo, workers=workers), strict=True):
        r["desc_checked"], r["desc_url"] = today, r["url"]
        if text == GONE:
            r["closed"] = True
        elif text == WRONG:   # the link finder picked another job: look for the right link again later
            r["link_how"] = "careers"
        elif text and (is_thin(r) or len(text) >= len(r.get("description") or "")):
            r["employer_location"] = where[:200]
            r["description"] = (f"Location on the employer's page: {where[:200]}\n" if where else "") + text
            r["description"] = r["description"][:MAX_DESC]
            r["desc_from"] = "employer"
            gained.append(r)
    return gained
