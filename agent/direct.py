"""Direct apply links. RemJobs only shows the employer's apply link to paying members, but every RemJobs job comes
from the employer's own public careers page. This finds the same job there (free), so Dorra applies directly.

Order: the employer's public job board (Greenhouse, Lever, Ashby, Workable, Recruitee, SmartRecruiters, Breezy,
BambooHR, Personio, Rippling), found by name or from links on the employer's website; then any page on the
employer's careers site that links the job by title; then the careers page itself; then a free Google search.
A RemJobs link is never shown.
"""
from __future__ import annotations

import html
import re
from datetime import date, timedelta
from difflib import SequenceMatcher
from functools import lru_cache
from urllib.parse import quote_plus, urljoin

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; Flous job agent)"}
ATS = ["greenhouse", "lever", "ashby", "workable", "recruitee", "smartrecruiters", "breezy", "bamboohr", "personio",
       "rippling"]
# links to a job board found on an employer's own website -> (ats, board name)
BOARD_LINK = [
    ("greenhouse", r"(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([a-z0-9_-]+)"),
    ("greenhouse", r"boards-api\.greenhouse\.io/v1/boards/([a-z0-9_-]+)"),
    ("lever", r"jobs\.(?:eu\.)?lever\.co/([a-z0-9_.-]+)"),
    ("ashby", r"jobs\.ashbyhq\.com/([a-z0-9_.%-]+)"),
    ("workable", r"apply\.workable\.com/([a-z0-9_-]+)"),
    ("recruitee", r"([a-z0-9-]+)\.recruitee\.com"),
    ("smartrecruiters", r"(?:jobs|careers)\.smartrecruiters\.com/([a-z0-9_-]+)"),
    ("breezy", r"([a-z0-9-]+)\.breezy\.hr"),
    ("bamboohr", r"([a-z0-9-]+)\.bamboohr\.com"),
    ("personio", r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)"),
    ("rippling", r"ats\.rippling\.com/([a-z0-9_-]+)"),
]
HTML_BOARDS = [r"https?://[a-z0-9-]+\.applytojob\.com", r"https?://[a-z0-9-]+\.teamtailor\.com",
               r"https?://[a-z0-9-]+\.pinpointhq\.com", r"https?://[a-z0-9-]+\.workable\.com"]
SKIP_TOKENS = {"embed", "api", "v1", "jobs", "careers", "www", "static", "assets"}


def _get(url: str, **kw):
    try:
        r = requests.get(url, headers=UA, timeout=kw.pop("timeout", 12), **kw)
        return r if r.ok else None
    except requests.RequestException:
        return None


def _json(url: str, **kw):
    r = _get(url, **kw)
    try:
        return r.json() if r is not None else None
    except ValueError:
        return None


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(s or "").lower()).strip()


LEVEL = re.compile(r"\b(junior|jr|senior|sr|lead|principal|staff|head|intern|internship|trainee|graduate|associate|"
                   r"manager|director|i|ii|iii|iv|1|2|3)\b")


def same_title(a: str, b: str) -> bool:
    """Same posting title, allowing punctuation and tiny wording changes but never a different level."""
    a, b = norm(a), norm(b)
    if not (a and b) or set(LEVEL.findall(a)) != set(LEVEL.findall(b)):
        return False
    return a == b or SequenceMatcher(None, a, b).ratio() >= 0.9


@lru_cache(maxsize=2048)
def board(ats: str, token: str) -> tuple[tuple[str, str], ...]:
    """(title, url) of every open job on one public job board; empty if the board does not exist."""
    t = token
    try:
        if ats == "greenhouse":
            d = _json(f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs") or {}
            rows = [(j["title"], j["absolute_url"]) for j in d.get("jobs", [])]
        elif ats == "lever":
            d = _json(f"https://api.lever.co/v0/postings/{t}", params={"mode": "json"})
            rows = [(j["text"], j["hostedUrl"]) for j in d] if isinstance(d, list) else []
        elif ats == "ashby":
            d = _json(f"https://api.ashbyhq.com/posting-api/job-board/{t}") or {}
            rows = [(j["title"], j["jobUrl"]) for j in d.get("jobs", [])]
        elif ats == "workable":
            d = _json(f"https://apply.workable.com/api/v1/widget/accounts/{t}") or {}
            rows = [(j["title"], j.get("url") or j.get("shortlink", "")) for j in d.get("jobs", [])]
        elif ats == "recruitee":
            d = _json(f"https://{t}.recruitee.com/api/offers/") or {}
            rows = [(j["title"], j["careers_url"]) for j in d.get("offers", [])]
        elif ats == "smartrecruiters":
            d = _json(f"https://api.smartrecruiters.com/v1/companies/{t}/postings", params={"limit": 100}) or {}
            rows = [(j["name"], f"https://jobs.smartrecruiters.com/{t}/{j['id']}") for j in d.get("content", [])]
        elif ats == "breezy":
            d = _json(f"https://{t}.breezy.hr/json")
            rows = [(j["name"], j["url"]) for j in d] if isinstance(d, list) else []
        elif ats == "bamboohr":
            d = _json(f"https://{t}.bamboohr.com/careers/list") or {}
            rows = [(j["jobOpeningName"], f"https://{t}.bamboohr.com/careers/{j['id']}") for j in d.get("result", [])]
        elif ats == "personio":
            r = _get(f"https://{t}.jobs.personio.de/xml")
            rows = [(html.unescape(n), f"https://{t}.jobs.personio.de/job/{i}") for i, n in
                    re.findall(r"<position>\s*<id>(\d+)</id>.*?<name>(.*?)</name>", r.text, re.S)] if r is not None else []
        elif ats == "rippling":
            d = _json(f"https://api.rippling.com/platform/api/ats/v1/board/{t}/jobs")
            rows = [(j["name"], j["url"]) for j in d] if isinstance(d, list) else []
        else:
            rows = []
    except (KeyError, TypeError, AttributeError):
        rows = []
    return tuple((str(a), str(b)) for a, b in rows if a and b)


def _anchors(page_url: str, text: str) -> list[tuple[str, str]]:
    out = []
    for href, inner in re.findall(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', text, re.S | re.I):
        label = re.sub(r"<[^>]+>", " ", inner)
        url = urljoin(page_url, html.unescape(href))
        if norm(label) and url.startswith("http"):
            out.append((label, url))
    return out


@lru_cache(maxsize=512)
def employer_site(domain: str) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...], str]:
    """Reads the employer's website: (job boards it links to, links found on its careers pages, careers page URL)."""
    boards, links, careers = [], [], ""
    pages = [f"https://{domain}/careers", f"https://{domain}/jobs", f"https://{domain}/join-us", f"https://{domain}"]
    extra: list[str] = []
    queue = list(pages)

    def follow(page: str) -> None:
        if len(extra) < 3 and page.startswith("http") and page not in extra and page not in pages:
            extra.append(page)
            queue.append(page)

    while queue:
        url = queue.pop(0)
        r = _get(url)
        if r is None:
            continue
        text = r.text[:800_000]
        if not careers and url != f"https://{domain}" and len(text) > 500:
            careers = r.url
        for ats, rx in BOARD_LINK:
            for tok in re.findall(rx, text, re.I):
                tok = tok.lower().strip(".")
                if tok not in SKIP_TOKENS and (ats, tok) not in boards:
                    boards.append((ats, tok))
        for rx in HTML_BOARDS:   # job boards with no open API: read their page and look for the title
            for host in dict.fromkeys(re.findall(rx, text, re.I)):
                follow(host + ("/apply" if "applytojob" in host else "/jobs" if "teamtailor" in host else ""))
        links += _anchors(r.url, text)
        if url == f"https://{domain}" and not careers:   # follow a "Careers" / "Jobs" link from the home page
            for label, href in _anchors(r.url, text):
                if re.search(r"\b(careers?|jobs|join us|work with us|we.re hiring)\b", label, re.I):
                    follow(href)
                    careers = careers or (href if href.startswith("http") else "")
    return tuple(boards), tuple(links), careers


def tokens(company: str, slug: str = "", domain: str = "") -> list[str]:
    name = norm(re.sub(r"\(.*?\)|,? (inc|llc|ltd|gmbh|sp z o o|s a|sa|bv)\b.*$", "", company, flags=re.I))
    cands = [slug, slug.replace("-", ""), name.replace(" ", ""), name.replace(" ", "-"), domain.split(".")[0]]
    return [t for t in dict.fromkeys(c.strip("-").lower() for c in cands) if t and t not in ("xx", "x") and len(t) > 1]


def find(title: str, company: str, slug: str = "", domain: str = "") -> tuple[str, str]:
    """Returns (url, how): how is "direct" (the job itself), "careers" (the employer's careers page) or "search"."""
    for tok in tokens(company, slug, domain):
        for ats in ATS:
            for t, u in board(ats, tok):
                if same_title(t, title):
                    return u, "direct"
    careers = ""
    if domain:
        boards, links, careers = employer_site(domain)
        for ats, tok in boards:
            for t, u in board(ats, tok):
                if same_title(t, title):
                    return u, "direct"
        for t, u in links:
            if same_title(t, title) and "remjobs" not in u:
                return u, "direct"
    if careers:
        return careers, "careers"
    return "https://www.google.com/search?q=" + quote_plus(f'"{title}" {company} apply'), "search"


@lru_cache(maxsize=1024)
def remjobs_company(name: str) -> dict[str, dict]:
    """RemJobs' own (free, public) search API gives the employer's website for each job id."""
    d = _json("https://www.remjobs.works/api/jobs", params={"q": name, "workplace": "remote"}, timeout=20) or {}
    return {str(x.get("id")): x.get("company") or {} for x in d.get("rows", [])}


def _domain(logo: str | None) -> str:
    return re.sub(r"^(https?://logos\.remjobs\.works/)?(domain:)?|\.png$", "", logo or "").lower()


def resolve(listings: list[dict], recheck_days: int = 3, today: str | None = None, workers: int = 8) -> int:
    """Replaces RemJobs links with the employer's own link. Jobs only found as a careers page or a search are
    tried again after a few days (the employer may publish it on its board). Returns how many got a direct link."""
    from .sources import pmap
    today = today or date.today().isoformat()
    redo = (date.fromisoformat(today) - timedelta(days=recheck_days)).isoformat()
    todo = [r for r in listings if "remjobs.works" in (r.get("via") or r.get("url") or "")
            and (r.get("link_how") != "direct") and (r.get("link_checked", "") <= redo or "remjobs.works" in r.get("url", ""))]

    def one(r):
        via = r.get("via") or r["url"]
        m = re.search(r"/job/([^/]+)/.*-([0-9a-f]{8,})$", via)
        slug, jid = (m.group(1), m.group(2)) if m else ("", "")
        co = remjobs_company(r.get("company", "")).get(jid, {}) if r.get("company") else {}
        return via, find(r.get("title", ""), r.get("company", ""), co.get("slug") or slug, _domain(co.get("logo")))

    found = 0
    for r, (via, (url, how)) in zip(todo, pmap(one, todo, workers=workers), strict=True):
        r.update(via=via, url=url, link_how=how, link_checked=today)
        found += how == "direct"
    return found


def resolve_jobs(jobs: list) -> int:
    """Same as resolve(), for this run's new matches (so Telegram cards carry the direct link too)."""
    rows = [{"title": j.title, "company": j.company, "url": j.url} for j in jobs]
    found = resolve(rows)
    for j, r in zip(jobs, rows, strict=True):
        if r.get("via"):
            j.url, j.via, j.link_how, j.link_checked = r["url"], r["via"], r["link_how"], r["link_checked"]
    return found
