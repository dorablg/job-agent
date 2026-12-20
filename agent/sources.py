"""Free job / internship / fellowship sources. No API keys needed."""
from __future__ import annotations

import html
import json
import time
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, UTC
from email.utils import parsedate_to_datetime

from concurrent.futures import ThreadPoolExecutor

import threading

import feedparser
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

UA = {"User-Agent": "Mozilla/5.0 (personal job-alert agent)"}
TIMEOUT = 30


@dataclass
class Job:
    id: str
    title: str
    company: str
    url: str
    description: str
    location: str = ""
    source: str = ""
    kind: str = "job"            # job | internship | fellowship
    work_mode: str = "remote"    # remote | hybrid | onsite | unknown
    posted: datetime | None = None
    tags: list[str] = field(default_factory=list)
    salary: str = ""

    # filled later
    category: str = ""
    fit: str = ""                # Excellent | Very good | Good (target jobs)
    check: dict | None = None    # AI screening verdict: keep, chance, family, visa, why
    employment: str = ""         # full-time | part-time | ""
    score: float = 0.0
    ats: float = 0.0
    matched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def clean(text: str | None) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _dt(value) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, tz=UTC)
        s = str(value)
        if s.isdigit():
            return datetime.fromtimestamp(int(s), tz=UTC)
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            d = parsedate_to_datetime(s)
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except Exception:
        return None


# One pooled, thread-safe-for-GET session: keep-alive connections + automatic retry of transient errors.
_SESSION = requests.Session()
_SESSION.headers.update(UA)
_SESSION.mount("https://", HTTPAdapter(pool_connections=32, pool_maxsize=32, max_retries=Retry(
    total=2, backoff_factor=0.8, status_forcelist=(500, 502, 503, 504), allowed_methods=frozenset({"GET"}),
    raise_on_status=False)))


def http_get(url: str, **kw) -> requests.Response:
    kw.setdefault("timeout", TIMEOUT)
    kw.pop("headers", None)  # the session already sends UA
    return _SESSION.get(url, **kw)


def _get(url, **kw):
    r = http_get(url, **kw)
    r.raise_for_status()
    return r.json()


def pmap(fn, items, workers: int = 8) -> list:
    """Order-preserving parallel map for I/O-bound calls (HTTP). Exceptions propagate per item via fn."""
    items = list(items)
    if len(items) <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as ex:
        return list(ex.map(fn, items))


def detect_kind(title: str, text: str) -> str:
    t = f"{title} {text[:400]}".lower()
    if re.search(r"\b(fellowship|fellows?\b|scholarship|grant|bootcamp|residency)", t):
        return "fellowship"
    if re.search(r"\b(intern|internship|trainee|apprentice|working student|werkstudent|graduate program)", t):
        return "internship"
    return "job"


def detect_mode(text: str, remote_flag: bool | None = None) -> str:
    t = text.lower()
    if "hybrid" in t:
        return "hybrid"
    if remote_flag or re.search(r"\b(remote|work from home|wfh|anywhere|online)\b", t):
        return "remote"
    if remote_flag is False:
        return "onsite"
    return "unknown"


# ---------------------------------------------------------------- sources

def remotive(search_terms: list[str]) -> list[Job]:
    out, seen = [], set()
    for term in search_terms[:6] or [""]:
        data = _get("https://remotive.com/api/remote-jobs", params={"search": term, "limit": 100})
        for j in data.get("jobs", []):
            if j["id"] in seen:
                continue
            seen.add(j["id"])
            desc = clean(j.get("description"))
            out.append(Job(
                id=f"remotive-{j['id']}", title=j["title"], company=j.get("company_name", ""),
                url=j["url"], description=desc, location=j.get("candidate_required_location", ""),
                source="Remotive", kind=detect_kind(j["title"], j.get("job_type", "")),
                work_mode="remote", posted=_dt(j.get("publication_date")),
                tags=j.get("tags") or [], salary=j.get("salary") or "",
            ))
    return out


def remoteok(_terms) -> list[Job]:
    data = _get("https://remoteok.com/api")
    out = []
    for j in data[1:]:
        if not isinstance(j, dict) or "id" not in j:
            continue
        desc = clean(j.get("description"))
        sal = f"${j['salary_min']}-{j['salary_max']}" if j.get("salary_min") else ""
        out.append(Job(
            id=f"remoteok-{j['id']}", title=j.get("position", ""), company=j.get("company", ""),
            url=j.get("url") or j.get("apply_url", ""), description=desc, location=j.get("location", ""),
            source="RemoteOK", kind=detect_kind(j.get("position", ""), desc), work_mode="remote",
            posted=_dt(j.get("epoch") or j.get("date")), tags=j.get("tags") or [], salary=sal,
        ))
    return out


def arbeitnow(_terms) -> list[Job]:
    out = []

    def page(n):
        try:
            return _get("https://www.arbeitnow.com/api/job-board-api", params={"page": n}).get("data", [])
        except Exception:
            return []

    for rows in pmap(page, range(1, 6), workers=5):
        for j in rows:
            desc = clean(j.get("description"))
            out.append(Job(
                id=f"arbeitnow-{j['slug']}", title=j["title"], company=j.get("company_name", ""),
                url=j["url"], description=desc, location=j.get("location", ""), source="Arbeitnow",
                kind=detect_kind(j["title"], " ".join(j.get("job_types") or [])),
                work_mode=detect_mode(f"{j['title']} {desc[:600]}", j.get("remote")),
                posted=_dt(j.get("created_at")), tags=j.get("tags") or [],
            ))
    return out


def jobicy(terms) -> list[Job]:
    raw, ids = [], set()
    for params in [{"count": 100}] + [{"count": 50, "tag": t} for t in terms[:6]]:
        try:
            for j in _get("https://jobicy.com/api/v2/remote-jobs", params=params).get("jobs", []):
                if j["id"] not in ids:
                    ids.add(j["id"])
                    raw.append(j)
        except Exception:
            continue
    out = []
    for j in raw:
        desc = clean(j.get("jobDescription") or j.get("jobExcerpt"))
        sal = f"{j.get('salaryMin')}-{j.get('salaryMax')} {j.get('salaryCurrency', '')}" if j.get("salaryMin") else ""
        out.append(Job(
            id=f"jobicy-{j['id']}", title=html.unescape(j["jobTitle"]), company=j.get("companyName", ""),
            url=j["url"], description=desc, location=j.get("jobGeo", ""), source="Jobicy",
            kind=detect_kind(j["jobTitle"], str(j.get("jobType", ""))), work_mode="remote",
            posted=_dt(j.get("pubDate")), tags=j.get("jobIndustry") or [], salary=sal,
        ))
    return out


def himalayas(terms) -> list[Job]:
    raw, ids = [], set()
    calls = [("https://himalayas.app/jobs/api", {"limit": 20, "offset": o}) for o in (0, 20, 40, 60, 80)]
    calls += [("https://himalayas.app/jobs/api/search", {"q": t}) for t in terms[:6]]
    for url, params in calls:
        try:
            for j in _get(url, params=params).get("jobs", []):
                if j["guid"] not in ids:
                    ids.add(j["guid"])
                    raw.append(j)
        except Exception:
            continue
    out = []
    if True:
        for j in raw:
            desc = clean(j.get("description") or j.get("excerpt"))
            out.append(Job(
                id=f"himalayas-{j['guid']}", title=j["title"], company=j.get("companyName", ""),
                url=j.get("applicationLink") or j["guid"], description=desc,
                location=", ".join(j.get("locationRestrictions") or []) or "Worldwide",
                source="Himalayas", kind=detect_kind(j["title"], j.get("employmentType", "")),
                work_mode="remote", posted=_dt(j.get("pubDate")), tags=j.get("categories") or [],
            ))
    return out


WORKMODE = {"remote": "remote", "hybrid": "hybrid", "on_site": "onsite"}
FOCUS_LOC = re.compile(r"london|united kingdom|\buk\b|england|italy|italia|milan|milano|rome|roma|turin|torino|"
                       r"bologna|florence|firenze|naples|napoli|padua|padova|pisa|trento|genoa|genova|verona|bergamo", re.I)


def set_focus(places: list[str]) -> None:
    """Places you want on-site roles in (from config.yaml) + remote markers, for company boards and Workable."""
    global FOCUS_LOC
    if any(str(p).strip() in ("*", "everywhere") for p in places):  # worldwide: keep every location
        FOCUS_LOC = re.compile(r"")
        return
    words = [re.escape(str(p).lower()) for p in places if p] + ["remote", "anywhere", "worldwide", "global", "emea", "europe",
                                                                  "tunisia", "tunisie", "tunis", "sousse", "sfax", "monastir", "ariana"]
    FOCUS_LOC = re.compile(r"(?<![a-z])(" + "|".join(sorted(set(words), key=len, reverse=True)) + r")(?![a-z])", re.I)


WORKABLE_PER_RUN = 100


def workable(_terms, searches: list[dict] | None = None) -> list[Job]:
    """Workable's job search. Each search: {location, workplace (optional), queries}.
    Tunisia searches keep only remote jobs open in Tunisia; London/Italy keep jobs located there."""
    out, seen = [], set()
    def flat(v):  # config lists may reuse another list (*name), which YAML nests
        return [y for x in v or [] for y in (flat(x) if isinstance(x, list) else [x])]
    pairs = [(srch, q) for srch in searches or [] for q in dict.fromkeys(flat(srch.get("queries")))]
    if len(pairs) > WORKABLE_PER_RUN:  # rotate: a different slice every 3-hour run, everything covered within a day
        slot = int(datetime.now(UTC).timestamp() // (3 * 3600))
        start = (slot * WORKABLE_PER_RUN) % len(pairs)
        pairs = [pairs[(start + i) % len(pairs)] for i in range(WORKABLE_PER_RUN)]

    def one(pair):
        srch, q = pair
        params = {"query": q}
        if srch["location"]:
            params["location"] = srch["location"]
        if srch.get("workplace"):
            params["workplace"] = srch["workplace"]
        try:
            return _get("https://jobs.workable.com/api/v1/jobs", params=params, timeout=(10, 20))
        except Exception:
            return None

    for (srch, _q), data in zip(pairs, pmap(one, pairs, workers=4), strict=True):
        where = srch["location"]
        if data is not None:
            for j in data.get("jobs", []):
                if j.get("id") in seen:
                    continue
                loc = j.get("location") or {}
                country, city = (loc.get("countryName") or ""), (loc.get("city") or "")
                if where.lower() == "tunisia":
                    if country.lower() != "tunisia":
                        continue
                    remote = j.get("workplace") == "remote"
                    location = "Tunisia (remote)" if remote else ", ".join(x for x in (city, "Tunisia") if x)
                elif not where:  # anywhere: remote, or on-site when the search asks for every workplace
                    if srch.get("workplace") == "remote" and j.get("workplace") != "remote":
                        continue
                    location = ", ".join(x for x in (city, country) if x) or "Remote"
                else:
                    location = ", ".join(x for x in (city, country) if x)
                    if not FOCUS_LOC.search(location):
                        continue
                seen.add(j.get("id"))
                desc = clean("\n".join(str(j.get(k) or "") for k in ("description", "requirementsSection", "benefitsSection")))
                emp = (j.get("employmentType") or "").replace("_", " ")
                out.append(Job(
                    id=f"workable-{j['id']}", title=j["title"], company=(j.get("company") or {}).get("title", ""),
                    url=j.get("url", ""), description=f"Employment type: {emp}\n{desc}", location=location,
                    source="Workable", kind=detect_kind(j["title"], emp),
                    work_mode=WORKMODE.get(j.get("workplace"), "unknown"), posted=_dt(j.get("created")),
                ))
    return out


COUNTRY_CODE = {"gb": "United Kingdom", "uk": "United Kingdom", "ie": "Ireland", "fr": "France", "de": "Germany",
                "it": "Italy", "es": "Spain", "pt": "Portugal", "nl": "Netherlands", "be": "Belgium", "ch": "Switzerland",
                "at": "Austria", "pl": "Poland", "se": "Sweden", "dk": "Denmark", "fi": "Finland", "no": "Norway",
                "lu": "Luxembourg", "cz": "Czechia", "ro": "Romania", "gr": "Greece", "ae": "UAE", "sa": "Saudi Arabia",
                "qa": "Qatar", "bh": "Bahrain", "kw": "Kuwait", "om": "Oman", "tn": "Tunisia", "ma": "Morocco", "eg": "Egypt"}
BOARDS_OK: set[str] = set()   # "ashby-monzo" ... boards that answered this run
LIVE_IDS: set[str] = set()    # every posting id those boards still list


def company_boards(_terms, boards: dict | None = None) -> list[Job]:
    """Jobs from company career pages (Greenhouse / Lever / Ashby), kept only in London, UK or Italy."""
    out = []

    def fetch_board(item):
        company, ats = item
        try:
            if ats == "greenhouse":
                data = _get(f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs", params={"content": "true"})
                rows = [(str(j["id"]), j["title"], j.get("absolute_url", ""), (j.get("location") or {}).get("name", ""),
                         clean(html.unescape(j.get("content") or "")), j.get("updated_at")) for j in data.get("jobs", [])]
            elif ats == "lever":
                data = _get(f"https://api.lever.co/v0/postings/{company}", params={"mode": "json"})
                rows = [(j["id"], j["text"], j.get("hostedUrl", ""), (j.get("categories") or {}).get("location", ""),
                         clean((j.get("descriptionPlain") or "") + "\n" + "\n".join(
                             f"{l.get('text', '')}\n{clean(l.get('content', ''))}" for l in j.get("lists") or [])),
                         j.get("createdAt", 0) / 1000 if j.get("createdAt") else None) for j in data]
            elif ats == "smartrecruiters":  # list only (no descriptions): title + place are enough for the AI check
                data = _get(f"https://api.smartrecruiters.com/v1/companies/{company}/postings", params={"limit": 100})
                rows = [(j["id"], j["name"], f"https://jobs.smartrecruiters.com/{company}/{j['id']}",
                         ", ".join(x for x in ((j.get("location") or {}).get("city"),
                                               COUNTRY_CODE.get(str((j.get("location") or {}).get("country", "")).lower(),
                                                                str((j.get("location") or {}).get("country", "")).upper()),
                                               "Remote" if (j.get("location") or {}).get("fullyRemote") else "") if x),
                         f"{j['name']} at {(j.get('company') or {}).get('name', company)}. "
                         f"{(j.get('experienceLevel') or {}).get('label', '')} {(j.get('typeOfEmployment') or {}).get('label', '')}.",
                         j.get("releasedDate")) for j in data.get("content", [])]
            elif ats == "recruitee":
                data = _get(f"https://{company}.recruitee.com/api/offers/")
                rows = [(str(j["id"]), j["title"], j.get("careers_url", ""),
                         ", ".join(x for x in (j.get("location"), j.get("country"), "Remote" if j.get("remote") else "") if x),
                         clean((j.get("description") or "") + "\n" + (j.get("requirements") or "")), j.get("created_at"))
                        for j in data.get("offers", [])]
            elif ats == "workable":
                data = _get(f"https://apply.workable.com/api/v1/widget/accounts/{company}")
                rows = [(j.get("shortcode", ""), j["title"], j.get("url") or j.get("shortlink", ""),
                         ", ".join(x for x in (j.get("city"), j.get("country"), "Remote" if j.get("telecommuting") else "") if x),
                         f"{j['title']} at {data.get('name', company)}. {j.get('employment_type') or ''}",
                         j.get("published_on") or j.get("created_at")) for j in data.get("jobs", [])]
            else:  # ashby
                data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{company}")
                rows = [(j["id"], j["title"], j.get("jobUrl", ""),
                         ", ".join([j.get("location") or ""] + [x.get("location", "") for x in j.get("secondaryLocations") or []]),
                         clean(j.get("descriptionPlain") or j.get("descriptionHtml") or ""), j.get("publishedAt"))
                        for j in data.get("jobs", []) if j.get("isListed", True)]
        except Exception:
            return None
        return rows

    items = list((boards or {}).items())
    for (company, ats), rows in zip(items, pmap(fetch_board, items, workers=12), strict=True):
        if rows is None:
            continue
        BOARDS_OK.add(f"{ats}-{company}")
        LIVE_IDS.update(f"{ats}-{company}-{r[0]}" for r in rows)
        name = {"trading212": "Trading 212", "complyadvantage": "ComplyAdvantage", "gocardless": "GoCardless",
                "oaknorth": "OakNorth", "truelayer": "TrueLayer", "elevenlabs": "ElevenLabs", "sumup": "SumUp",
                "9fin": "9fin", "weloglobal": "Welo Global", "checkout.com": "Checkout.com", "lemfi": "LemFi",
                "seon": "SEON", "openai": "OpenAI", "n8n": "n8n", "langchain": "LangChain", "grafanalabs": "Grafana Labs",
                "huggingface": "Hugging Face", "5ca": "5CA", "helpscout": "Help Scout", "gitlab": "GitLab",
                "deepgram": "Deepgram", "posthog": "PostHog"}.get(company, company.title())
        for jid, title, url, location, desc, posted in rows:
            if not FOCUS_LOC.search(location or ""):
                continue
            out.append(Job(
                id=f"{ats}-{company}-{jid}", title=title, company=name, url=url, description=desc,
                location=location, source=f"{name} careers", kind=detect_kind(title, desc[:300]),
                work_mode=detect_mode(f"{title} {location} {desc[:1500]}"), posted=_dt(posted),
            ))
    return out


ACADEMIC_TITLE = re.compile(r"research|machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|data scien|"
                            r"\bnlp\b|computer vision|intern|ktp|graduate|software engineer", re.I)
ACADEMIC_SKIP = re.compile(r"faculty position|postdoc|post-doc|post doctoral|postdoctoral|lecturer|professor|reader in|chair in|studentship|"
                           r"\bphd\b|research fellow|head of|director|manager|senior|principal|technician|administrator", re.I)


def jobs_ac_uk(_terms, queries: list[str] | None = None, max_details: int = 40) -> list[Job]:
    """UK university & research-institute jobs (jobs.ac.uk search + the JobPosting data on each job page)."""
    links: dict[str, str] = {}
    for q in queries or []:
        try:
            r = http_get("https://www.jobs.ac.uk/search/", params={"keywords": q, "sortOrder": "1"},
                             headers=UA, timeout=TIMEOUT)
            r.raise_for_status()
        except Exception:
            continue
        for href, text in re.findall(r'<a[^>]+href="(/job/[A-Z0-9]+/[^"]+)"[^>]*>(.*?)</a>', r.text, re.S):
            title = clean(text)
            if title and ACADEMIC_TITLE.search(title) and not ACADEMIC_SKIP.search(title):
                links.setdefault(href, title)
    out = []
    picked = list(links.items())[:max_details]

    def details(item) -> dict | None:
        try:
            page = http_get("https://www.jobs.ac.uk" + item[0]).text
            m = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
            return json.loads(m.group(1)) if m else {}
        except Exception:
            return None
        finally:
            time.sleep(0.4)  # be polite (4 workers -> ~10 requests/s at most)

    for (href, title), d in zip(picked, pmap(details, picked, workers=4), strict=True):
        url = "https://www.jobs.ac.uk" + href
        if d is None:
            continue
        if isinstance(d, list):
            d = next((x for x in d if isinstance(x, dict) and x.get("@type") == "JobPosting"), {})
        org = d.get("hiringOrganization") or {}
        loc = d.get("jobLocation") or {}
        if isinstance(loc, list):
            loc = loc[0] if loc else {}
        addr = (loc.get("address") or {}) if isinstance(loc, dict) else {}
        city = addr.get("addressLocality") or addr.get("addressRegion") or ""
        country = addr.get("addressCountry") or "United Kingdom"
        if isinstance(country, dict):
            country = country.get("name", "United Kingdom")
        country = {"GB": "United Kingdom", "UK": "United Kingdom"}.get(str(country), str(country))
        sal = d.get("baseSalary") or {}
        salary = ""
        if isinstance(sal, dict):
            v = sal.get("value") or {}
            if isinstance(v, dict) and (v.get("minValue") or v.get("value")):
                salary = f"£{v.get('minValue') or v.get('value')}" + (f"–£{v['maxValue']}" if v.get("maxValue") else "")
        desc = clean(d.get("description") or "")
        deadline_txt = f"\nApplication deadline: {d['validThrough'][:10]}" if d.get("validThrough") else ""
        out.append(Job(
            id=f"jobsacuk-{href.split('/')[2]}", title=clean(d.get("title") or title),
            company=clean(org.get("name") if isinstance(org, dict) else str(org)) or "University",
            url=url, description=desc + deadline_txt, location=", ".join(x for x in (city, country) if x),
            source="jobs.ac.uk", kind=detect_kind(title, desc[:400]),
            work_mode=detect_mode(f"{title} {desc[:1500]}") if re.search(r"remote|hybrid", desc[:1500], re.I) else "onsite",
            posted=_dt(d.get("datePosted")), salary=salary,
        ))
    return out


EVENT_RE = re.compile(r"\b(conference|summit|forum|symposium|congress|hackathon|bootcamp|boot camp|workshop|"
                      r"summer (school|program|programme|camp|course|institute|academy|research)|winter school|spring school|"
                      r"exchange|study (visit|tour)|youth camp|leadership camp|leadership (program|programme)|"
                      r"training (program|programme)|competition|challenge|festival|expo|delegation|youth assembly|"
                      r"model united nations|innovation week|tech week)\b", re.I)


def rss_kind(title: str, body: str) -> str:
    """Opportunity-site posts: scholarships/fellowships stay 'fellowship'; travel programs & events become 'event'."""
    if re.search(r"\b(scholarship|fellowship|fellows)\b", title, re.I) and not re.search(r"exchange|summer|conference", title, re.I):
        return "fellowship"
    if EVENT_RE.search(title):
        return "event"
    return detect_kind(title, body)


ADZUNA_COUNTRY = {"gb": "United Kingdom", "it": "Italy", "de": "Germany", "nl": "Netherlands", "es": "Spain",
                  "be": "Belgium", "ch": "Switzerland", "at": "Austria", "pl": "Poland", "fr": "France",
                  "us": "United States", "ca": "Canada", "au": "Australia", "nz": "New Zealand", "sg": "Singapore",
                  "in": "India", "za": "South Africa", "br": "Brazil", "mx": "Mexico"}
ADZUNA_CURRENCY = {"gb": "GBP", "ch": "CHF", "pl": "PLN", "us": "USD", "ca": "CAD", "au": "AUD", "nz": "NZD",
                   "sg": "SGD", "in": "INR", "za": "ZAR", "br": "BRL", "mx": "MXN"}


def adzuna(_terms, opts: dict | None = None) -> list[Job]:
    """Adzuna job search engine (free developer key). Rotates country x query pairs so each run stays small:
    8 runs a day x `per_run` searches stays under the free limit (250 searches a day)."""
    import os as _os
    app_id, app_key = _os.getenv("ADZUNA_APP_ID", "").strip(), _os.getenv("ADZUNA_APP_KEY", "").strip()
    opts = opts or {}
    if not (app_id and app_key):
        return []
    pairs = [(c, q) for c in opts.get("countries", []) for q in opts.get("queries", [])]
    if not pairs:
        return []
    per_run = opts.get("per_run", 28)
    slot = int(datetime.now(UTC).timestamp() // (3 * 3600))  # changes every 3 hours
    start = (slot * per_run) % len(pairs)
    batch = [pairs[(start + i) % len(pairs)] for i in range(min(per_run, len(pairs)))]
    out, seen = [], set()
    for country, q in batch:
        try:
            r = http_get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", headers=UA, timeout=TIMEOUT,
                             params={"app_id": app_id, "app_key": app_key, "what": q, "results_per_page": 50,
                                     "max_days_old": opts.get("max_days_old", 21), "content-type": "application/json"})
            if r.status_code == 429:
                break  # daily/minute limit reached: try again next run
            data = r.json() if r.ok else {}
        except Exception:
            continue
        for j in data.get("results", []):
            jid = f"adzuna-{j.get('id')}"
            if jid in seen:
                continue
            seen.add(jid)
            area = (j.get("location") or {}).get("display_name") or ""
            country_name = ADZUNA_COUNTRY.get(country, country.upper())
            loc = area if country_name.lower() in area.lower() else ", ".join(x for x in (area, country_name) if x)
            title, desc = clean(j.get("title")), clean(j.get("description"))
            sal = ""
            if j.get("salary_min"):
                sal = f"{int(j['salary_min'])}" + (f"–{int(j['salary_max'])}" if j.get("salary_max") else "") + \
                      f" {ADZUNA_CURRENCY.get(country, 'EUR')}"
            contract = " ".join(x for x in (j.get("contract_time"), j.get("contract_type")) if x).replace("_", "-")
            out.append(Job(
                id=jid, title=title, company=clean((j.get("company") or {}).get("display_name", "")),
                url=j.get("redirect_url", ""), description=(f"Contract: {contract}\n" if contract else "") + desc,
                location=loc, source="Adzuna", kind=detect_kind(title, desc[:300]),
                work_mode=detect_mode(f"{title} {desc[:600]}") if re.search(r"remote|hybrid", f"{title} {desc}", re.I) else "unknown",
                posted=_dt(j.get("created")), salary=sal,
            ))
        time.sleep(2.6)  # free plan: max 25 searches per minute
    return out


# A role tied to another city / country ("Native French speaker in Paris?", "US-based pros", "Austin's engineers")
_ELSEWHERE = re.compile(r"\b(in|from|based in|living in)\s+(?!tunisia|africa|anywhere|any country|the world|your|our|ai\b|english|french|arabic)"
                        r"[A-Z][a-zA-Z]+(?:[ -][A-Z][a-zA-Z]+)?\s*\?|\b[A-Z][a-zA-Z]+(?:[ -][A-Z][a-zA-Z]+)?[-' ](area|based)\b|"
                        r"\bUS-based\b|\bU\.S\.|\b[A-Z][a-z]+'s (senior|growing|SaaS|engineers|professionals)|"
                        r"\bin the (US|USA|UK|UAE|EU)\b|"
                        r"\b(engineers?|professionals?|speakers?|pros|experts?|developers?|veterans?|scientists?|analysts?) "
                        r"(in|from|based in) (?!Tunisia)[A-Z][a-z]+", re.UNICODE)
# language roles she can't do (she speaks Arabic, French, English)
_OTHER_LANG = re.compile(r"\b(italian|japanese|mandarin|chinese|cantonese|korean|dutch|german|spanish|portuguese|russian|"
                         r"polish|turkish|hindi|swedish|danish|norwegian|finnish|greek|hebrew|thai|vietnamese|indonesian|"
                         r"malay|tagalog|ukrainian|czech|romanian|hungarian|bengali|urdu|tamil|telugu|swahili)\b", re.I)
_SENIOR_ROLE = re.compile(r"\b(principal|staff|senior|director|lead|head of|\d+\+? years)\b", re.I)


def alignerr(_terms, opts: dict | None = None) -> list[Job]:
    """Alignerr (Labelbox) public board of paid, remote AI-training contracts (hourly, paid weekly).
    Keeps roles open from anywhere: drops the ones written for one city / country and senior-only roles."""
    opts = opts or {}

    def search(q: str) -> list[dict]:
        try:
            return _get("https://www.alignerr.com/api/jobs", params={"limit": 60, "offset": 0, "search": q}).get("jobs", [])
        except Exception:
            return []

    out, seen_ids, seen_titles = [], set(), set()
    for rows in pmap(search, list(opts.get("searches", ["python", "data", "ai"])), workers=4):
        for j in rows:
            jid, title = j.get("id"), clean(j.get("title"))
            desc = clean(j.get("description"))
            if not jid or jid in seen_ids or not title:
                continue
            seen_ids.add(jid)
            if _ELSEWHERE.search(desc) or _SENIOR_ROLE.search(f"{title} {desc}") or _OTHER_LANG.search(title):
                continue
            key = title.lower()
            if key in seen_titles:  # the same role is often posted once per city
                continue
            seen_titles.add(key)
            pay = j.get("pay") or ""
            out.append(Job(
                id=f"alignerr-{jid}", title=title, company="Alignerr (Labelbox)",
                url="https://www.alignerr.com" + (j.get("applyUrl") or f"/jobs/{jid}"),
                description=f"Employment type: freelance hourly contract (paid weekly). Pay: {pay}. Remote.\n{desc}\n"
                            f"Category: {j.get('category', '')}",
                location="Remote (worldwide)", source="Alignerr", kind="job", work_mode="remote", salary=pay,
                tags=["contract", "ai training"],
            ))
            if len(out) >= opts.get("max_jobs", 80):
                return out
    return out


def _rotate(pairs: list, per_run: int) -> list:
    """A different slice of (place, query) pairs every 3-hour run: everything covered over a day, within free limits."""
    if len(pairs) <= per_run:
        return pairs
    start = (int(datetime.now(UTC).timestamp() // (3 * 3600)) * per_run) % len(pairs)
    return [pairs[(start + i) % len(pairs)] for i in range(per_run)]


def jooble(_terms, opts: dict | None = None) -> list[Job]:
    """Jooble job search engine (free API key from jooble.org/api/about). Env: JOOBLE_API_KEY."""
    import os as _os
    key, opts = _os.getenv("JOOBLE_API_KEY", "").strip(), opts or {}
    if not key:
        return []
    pairs = _rotate([(loc, q) for loc in opts.get("locations", []) for q in opts.get("queries", [])], opts.get("per_run", 24))

    def one(pair):
        loc, q = pair
        try:
            r = _SESSION.post(f"https://jooble.org/api/{key}", json={"keywords": q, "location": loc, "page": "1"},
                              timeout=TIMEOUT)
            return r.json().get("jobs", []) if r.ok else []
        except Exception:
            return []

    out, seen = [], set()
    for (loc, _q), rows in zip(pairs, pmap(one, pairs, workers=4), strict=True):
        for j in rows:
            jid, title = str(j.get("id") or j.get("link", "")), clean(j.get("title"))
            if not jid or jid in seen or not title:
                continue
            seen.add(jid)
            desc = clean(j.get("snippet"))
            out.append(Job(
                id=f"jooble-{jid}", title=title, company=clean(j.get("company")), url=j.get("link", ""),
                description=f"Employment type: {j.get('type') or ''}\n{desc}", location=clean(j.get("location")) or loc,
                source=f"Jooble ({j.get('source') or 'web'})", kind=detect_kind(title, desc[:300]),
                work_mode=detect_mode(f"{title} {j.get('location', '')} {desc[:800]}"), posted=_dt(j.get("updated")),
                salary=clean(j.get("salary")),
            ))
    return out


def reed(_terms, opts: dict | None = None) -> list[Job]:
    """Reed.co.uk (UK's biggest job board), free API key from reed.co.uk/developers/jobseeker. Env: REED_API_KEY."""
    import os as _os
    key, opts = _os.getenv("REED_API_KEY", "").strip(), opts or {}
    if not key:
        return []
    pairs = _rotate([(loc, q) for loc in opts.get("locations", ["London"]) for q in opts.get("queries", [])],
                    opts.get("per_run", 24))

    def one(pair):
        loc, q = pair
        params = {"keywords": q, "resultsToTake": 100}
        if loc.lower() not in ("", "uk", "united kingdom"):
            params["locationName"] = loc
        try:
            r = _SESSION.get("https://www.reed.co.uk/api/1.0/search", params=params, auth=(key, ""), timeout=TIMEOUT)
            return r.json().get("results", []) if r.ok else []
        except Exception:
            return []

    out, seen = [], set()
    for rows in pmap(one, pairs, workers=4):
        for j in rows:
            jid = j.get("jobId")
            if not jid or jid in seen:
                continue
            seen.add(jid)
            lo, hi = j.get("minimumSalary"), j.get("maximumSalary")
            salary = f"£{int(lo):,}" + (f"–£{int(hi):,}" if hi and hi != lo else "") if lo else ""
            d = str(j.get("date") or "")  # dd/mm/yyyy
            posted = _dt(f"{d[6:10]}-{d[3:5]}-{d[0:2]}") if len(d) == 10 else None
            title, desc = clean(j.get("jobTitle")), clean(j.get("jobDescription"))
            out.append(Job(
                id=f"reed-{jid}", title=title, company=clean(j.get("employerName")), url=j.get("jobUrl", ""),
                description=desc, location=f"{j.get('locationName') or ''}, United Kingdom".strip(", "),
                source="Reed", kind=detect_kind(title, desc[:300]),
                work_mode=detect_mode(f"{title} {j.get('locationName', '')} {desc[:800]}"), posted=posted, salary=salary,
            ))
    return out


# Titles worth opening on Tunisian boards (the rest of a board is mostly industry, sales and maintenance)
_TN_TECH = re.compile(r"data|donn[ée]es|\bia\b|\bai\b|intelligence artificielle|machine learning|deep learning|python|"
                      r"d[ée]velopp|developer|logiciel|software|full ?stack|back-?end|front-?end|devops|cloud|web|mobile|"
                      r"informatique|\bit\b|syst[èe]mes? d.information|digital|num[ée]rique|qa\b|test|qualit[ée] logiciel|"
                      r"support (technique|informatique|applicatif)|help ?desk|analyste|analyst|business analyst|bi\b|"
                      r"power bi|consultant|fintech|mon[ée]tique|paiement|payment|fraude?|kyc|aml|conformit[ée]|"
                      r"stage|stagiaire|pfe|fin d.[ée]tudes|sivp|alternance|ing[ée]nieur|engineer|product owner|scrum", re.I)
_KJ_LINE = re.compile(r"^- \[(?P<title>[^\]]+)\]\((?P<url>https://www\.keejob\.com/offres-emploi/(?P<id>\d+)/[^)]+\.md)\):\s*"
                      r"(?P<rest>.+)$")


def keejob(_terms, opts: dict | None = None) -> list[Job]:
    """Keejob.com, a major Tunisian job board. It publishes every active offer for tools at /llms-full.txt (one line
    each: title, company, place, contract, work mode, date), with a Markdown page per offer. We open only tech-related
    titles. Work mode (on-site / hybrid / remote) and the expiry date come from the offer itself."""
    opts = opts or {}
    try:
        text = http_get("https://www.keejob.com/llms-full.txt").text
    except Exception:
        return []
    rows, seen = [], set()
    for line in text.splitlines():
        m = _KJ_LINE.match(line.strip())
        if not m or m["id"] in seen or not _TN_TECH.search(m["title"]):
            continue
        seen.add(m["id"])
        rows.append(m)
    rows = rows[:opts.get("max_details", 150)]

    def details(m):
        try:
            return http_get(m["url"]).text
        except Exception:
            return ""
        finally:
            time.sleep(0.3)  # polite: 4 workers -> ~10 pages a second at most

    out = []
    for m, md in zip(rows, pmap(details, rows, workers=4), strict=True):
        parts = [p.strip() for p in m["rest"].split("·")]
        company = parts[0] if parts else ""
        field = lambda name, md=md: (re.search(rf"\*\*{name}\*\*\s*:\s*(.+)", md) or [None, ""])[1].strip()
        place = field("Lieu") or (parts[1] if len(parts) > 1 else "Tunisie")
        mode = (field("Mode de travail") or (parts[3] if len(parts) > 3 else "")).lower()
        contract = field("Type de contrat") or (parts[2] if len(parts) > 2 else "")
        expires, published = field("Date d'expiration"), field("Date de publication")
        body = md.split("## Description", 1)[-1] if md else ""
        title = m["title"].strip()
        desc = clean(f"Contrat: {contract}. Mode: {mode}. Expérience: {field('Expérience')}. Études: {field('Niveau d.études')}.\n"
                     f"{body[:7000]}" + (f"\nApplication deadline: {expires[:10]}" if expires else ""))
        kind = "internship" if re.search(r"\bstage|stagiaire|\bpfe\b|fin d.[ée]tudes|intern", f"{title} {contract}", re.I) else "job"
        out.append(Job(
            id=f"keejob-{m['id']}", title=title, company=company, url=m["url"][:-3] + "/",
            description=desc, location=place, source="Keejob (Tunisia)", kind=kind,
            work_mode="remote" if "télétravail" in mode or "teletravail" in mode else "hybrid" if "hybride" in mode else "onsite",
            posted=_dt(published[:10]) if published else None,
        ))
    return out


def curated(_terms, items: list | None = None) -> list[Job]:
    """Hand-picked programs found by web research (volunteer calls, ambassador programs, AI schools...).
    They stay listed until their deadline passes; 'rolling' ones stay until removed from config.yaml."""
    out = []
    for it in items or []:
        dl = str(it.get("deadline", "")).strip()
        desc = it.get("description", "") + (f"\nDeadline: {dl}" if re.match(r"\d{4}-\d{2}-\d{2}", dl) else
                                            f"\nApplication window: {dl or 'rolling'} (check the official page).")
        j = Job(id="curated-" + re.sub(r"[^a-z0-9]+", "-", it["title"].lower()).strip("-")[:60], title=it["title"],
                company=it.get("org", ""), url=it["url"], description=desc, location=it.get("location", "Online"),
                source="Curated (web research)", kind=it.get("kind", "event"),
                work_mode=it.get("mode", "remote"))
        j.category = it.get("category", "")
        j.fit = "Excellent"
        j.score = 95.0
        j.check = {"keep": True, "chance": int(it.get("chance", 70)), "family": it.get("family", "event"),
                   "visa": it.get("visa", "none"), "why": it.get("why", "")}
        extra = {k: it[k] for k in ("hire", "career", "geo", "currency", "salary", "schedule") if k in it}
        if extra:   # verified by hand: give it the same priority score the AI check would
            from .screen import priority
            j.check.update(extra, employer="foreign")
            j.check["priority"] = priority(j.check)
        out.append(j)
    return out


def devpost(_terms, opts: dict | None = None) -> list[Job]:
    """Open & upcoming hackathons on Devpost (most are online, so joinable from Tunisia)."""
    opts = opts or {}
    out, seen = [], set()
    for theme in opts.get("themes", [""]):
        for page in range(1, opts.get("pages", 2) + 1):
            params = {"status[]": ["upcoming", "open"], "per_page": 50, "page": page, "order_by": "deadline"}
            if theme:
                params["themes[]"] = theme
            try:
                hs = _get("https://devpost.com/api/hackathons", params=params).get("hackathons", [])
            except Exception:
                break
            for h in hs:
                if h.get("id") in seen:
                    continue
                seen.add(h.get("id"))
                dates = h.get("submission_period_dates") or ""  # "Oct 01 - Nov 12, 2026"
                m = re.search(r"-\s*([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})", dates) or re.search(r"([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})", dates)
                end = f"{m.group(2)} {m.group(1)} {m.group(3)}" if m else ""
                loc = (h.get("displayed_location") or {}).get("location") or "Online"  # can be null
                themes = ", ".join(t.get("name", "") for t in h.get("themes") or [])
                prize = clean(str(h.get("prize_amount", "")))
                desc = (f"Hackathon by {h.get('organization_name') or 'Devpost'}. Themes: {themes}. Prizes: {prize}. "
                        f"Submission period: {dates}. Registrations: {h.get('registrations_count', '')}. "
                        f"{'Online event: join from anywhere.' if 'online' in loc.lower() else 'In-person event in ' + loc + '.'} "
                        f"Free to join. Technology / coding hackathon." + (f"\nDeadline: {end}" if end else ""))
                out.append(Job(
                    id=f"devpost-{h.get('id')}", title=f"{h.get('title', '')} (hackathon)", company=h.get("organization_name") or "Devpost",
                    url=h.get("url", ""), description=desc, location=loc, source="Devpost", kind="event",
                    work_mode="remote" if "online" in loc.lower() else "onsite", salary=prize,
                ))
    return out


def gdg_events(_terms, opts: dict | None = None) -> list[Job]:
    """Google Developer Groups events: online AI events, events of chapters in your places (incl. Tunisia)."""
    from .match import written_in  # local import: match imports this module
    opts = opts or {}
    places = [p.lower() for p in opts.get("chapters", [])]
    topic = re.compile(opts.get("topics_regex", r"\b(ai|ml|gemini|machine learning|deep learning|data|llm|genai|devfest|"
                                                r"build with ai|tensorflow|keras|cloud|agent|fintech|hackathon)\b"), re.I)
    out = []
    for page in range(1, opts.get("pages", 6) + 1):
        try:
            d = _get("https://gdg.community.dev/api/event_slim/", params={"status": "Live", "page_size": 100, "page": page})
        except Exception:
            break
        for e in d.get("results", []):
            title, chapter = clean(e.get("title", "")), e.get("chapter_title", "")
            desc = clean(e.get("description") or e.get("description_short") or "")[:3000]
            virtual = (e.get("audience_type") or "").upper() == "VIRTUAL"
            local = any(p in chapter.lower() for p in places)
            if not (local or (virtual and topic.search(f"{title} {desc[:600]}"))):
                continue
            if written_in(f"{title} {desc}") and not re.search(r"tunis|sousse|sfax|monastir|bizerte|gabes|nabeul|kairouan", chapter, re.I):
                continue  # in a language she doesn't read (Tunisian chapters write French/English/Arabic)
            when = (e.get("start_date") or "")[:10]
            out.append(Job(
                id=f"gdg-{e.get('id')}", title=f"{title} — {chapter}", company=chapter,
                url=e.get("static_url") or e.get("custom_tickets_url") or e.get("url") or "https://gdg.community.dev/events/",
                description=(f"Google Developer Group event ({'online' if virtual else 'in person'}), free community event. "
                             f"{desc}\nDeadline: {when}" if when else desc),
                location="Online" if virtual else chapter.replace("GDG", "").strip(), source="GDG", kind="event",
                work_mode="remote" if virtual else "onsite", posted=_dt(e.get("start_date")),
            ))
        if not d.get("next"):
            break
    return out


def wp_search(_terms, opts: dict | None = None) -> list[Job]:
    """Searches opportunity sites (WordPress) and reads FULL posts, so real deadlines and funding details are known."""
    opts = opts or {}
    after = (datetime.now(UTC) - timedelta(days=opts.get("days", 75))).strftime("%Y-%m-%dT00:00:00")
    out, seen = [], set()

    def site_posts(site: str) -> list[list]:
        """All queries for one site, one request at a time (polite); sites themselves run in parallel."""
        res = []
        for q in opts.get("queries", []):
            try:
                r = http_get(site.rstrip("/") + "/wp-json/wp/v2/posts",
                             params={"search": q, "per_page": opts.get("per_query", 30), "after": after,
                                     "_fields": "id,link,date,title,content"})
                posts = r.json() if r.ok else []
            except Exception:
                posts = []
            res.append(posts if isinstance(posts, list) else [])
            time.sleep(0.2)
        return res

    sites = list(opts.get("sites", []))
    for site, batches in zip(sites, pmap(site_posts, sites, workers=8), strict=True):
        for posts in batches:
            for p in posts:
                link = p.get("link", "")
                if not link or link in seen:
                    continue
                seen.add(link)
                title = clean((p.get("title") or {}).get("rendered", ""))
                body = clean((p.get("content") or {}).get("rendered", ""))[:9000]
                if re.match(r"^\d+\s+\w+", title) or re.search(r"\b(how to|tips|currently open|list of)\b", title, re.I):
                    continue  # round-up / advice articles, not an opportunity
                out.append(Job(
                    id=f"wp-{link}", title=title, company="", url=link, description=body,
                    location="", source=re.sub(r"^https?://(www\.)?", "", site).split("/")[0],
                    kind=rss_kind(title, body), work_mode=detect_mode(f"{title} {body[:800]}"),
                    posted=_dt(p.get("date")),
                ))
    return out


def rss(feeds: list[str]) -> list[Job]:
    """Fellowship / scholarship / internship feeds (Opportunity Desk etc.)."""
    out = []
    for feed_url in feeds:
        r = http_get(feed_url, timeout=(10, 30))
        r.raise_for_status()
        f = feedparser.parse(r.content)
        name = f.feed.get("title", feed_url)
        for e in f.entries:
            body = clean(e.get("content", [{}])[0].get("value") if e.get("content") else e.get("summary"))
            title = clean(e.get("title"))
            company = ""  # opportunity blogs: the real organisation is inside the post
            if "weworkremotely" in feed_url and ": " in title:  # "Company: Job title"
                company, title = title.split(": ", 1)
            out.append(Job(
                id=f"rss-{e.get('id') or e.get('link')}", title=title, company=company, url=e.get("link", ""),
                description=body, location="", source=name,
                kind=detect_kind(title, body) if "weworkremotely" in feed_url else rss_kind(title, body),
                work_mode="remote" if "weworkremotely" in feed_url else detect_mode(f"{title} {body[:800]}"),
                posted=_dt(e.get("published") or e.get("updated")),
                tags=[t.get("term", "") for t in e.get("tags", [])],
            ))
    return out


REMJOBS_ROLES = ["customer-support", "operations", "finance-legal", "data", "ai-machine-learning", "software-engineering"]


def remjobs(_terms, opts: dict | None = None) -> list[Job]:
    """RemJobs: remote roles read from employers' own career pages that someone living in Tunisia can apply to
    (open worldwide, to a region that includes Tunisia, or naming Tunisia). Title-level data only (no description):
    the AI check judges the rest, and the link opens the job page with the employer's apply link."""
    o = opts or {}
    pages = int(o.get("pages", 3))
    params = [dict(country="TN", workplace="remote", role=r, seniority=sen, page=p)
              for r in o.get("roles", REMJOBS_ROLES) for sen in o.get("seniority", ["entry", "internship", "mid"])
              for p in range(1, pages + 1)]
    params += [dict(country="TN", workplace="remote", q=q, page=1) for q in o.get("queries", [])]

    def one(pr):
        try:
            return _get("https://www.remjobs.works/api/jobs", params=pr, timeout=(10, 20)).get("rows", [])
        except Exception:
            return []

    out, seen = [], set()
    for rows in pmap(one, params, workers=4):
        for r in rows:
            if r.get("id") in seen or r.get("closed"):
                continue
            seen.add(r.get("id"))
            co = r.get("company") or {}
            slug = re.sub(r"[^a-z0-9]+", "-", r["title"].lower()).strip("-")
            regions = ", ".join(r.get("regions") or [])
            where = {"worldwide": "Worldwide", "middle-east-africa": "Middle East & Africa", "europe": "Europe (EMEA)"}
            loc = ", ".join(where.get(x, x) for x in r.get("regions") or []) or "Remote"
            if r.get("cc") == "TN":
                loc = "Tunisia (remote)"
            sal = r.get("salary") or {}
            pay = ""
            if isinstance(sal, dict) and (sal.get("min") or sal.get("max")):
                pay = f"{sal.get('currency', '')} {sal.get('min') or ''}-{sal.get('max') or ''} {sal.get('period', '')}".strip()
            posted = None
            if isinstance(r.get("posted"), (int, float)) and r["posted"] > 10000:  # days since 1970
                posted = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(days=int(r["posted"]))
            out.append(Job(
                id=f"remjobs-{r['id']}", title=r["title"], company=co.get("name", ""),
                url=f"https://www.remjobs.works/job/{co.get('slug', '')}/{slug}-{r['id']}",
                description=(f"{r['title']} at {co.get('name', '')}. Remote, open to people in Tunisia "
                             f"(RemJobs: {regions or 'country'}). Seniority: {r.get('seniority', '')}. "
                             f"Type: {r.get('type', '')}. Team: {r.get('role', '')}. Skills: {', '.join(map(str, r.get('skills') or []))}."),
                location=loc, source="RemJobs", kind="internship" if r.get("seniority") == "internship" else "job",
                work_mode="remote", posted=posted, salary=pay))
    return out


def workingnomads(_terms) -> list[Job]:
    """Working Nomads' public feed of remote jobs (with descriptions and the regions each one is open to)."""
    return [Job(
            id="workingnomads-" + (re.findall(r"\d+", j.get("url", "")) or [j.get("title", "")])[-1], title=j.get("title", ""), company=j.get("company_name", ""),
            url=j.get("url", ""), description=clean(j.get("description", "")), location=j.get("location") or "Remote",
            source="Working Nomads", kind=detect_kind(j.get("title", ""), ""), work_mode="remote",
            posted=_dt(j.get("pub_date")), tags=[t for t in (j.get("tags") or "").split(",") if t])
        for j in _get("https://www.workingnomads.com/api/exposed_jobs/") or []]


SOURCES = {
    "alignerr": alignerr,
    "jooble": jooble,
    "keejob": keejob,
    "reed": reed,
    "workable": workable,
    "company_boards": company_boards,
    "jobs_ac_uk": jobs_ac_uk,
    "wp_search": wp_search,
    "adzuna": adzuna,
    "devpost": devpost,
    "curated": curated,
    "gdg_events": gdg_events,
    "remotive": remotive,
    "remoteok": remoteok,
    "arbeitnow": arbeitnow,
    "jobicy": jobicy,
    "himalayas": himalayas,
    "remjobs": remjobs,
    "workingnomads": workingnomads,
}


def run_with_deadline(tasks: list, seconds: float) -> list:
    """Runs callables in parallel daemon threads and waits at most `seconds` overall. Results keep the task order;
    a task still running at the deadline gives None (its thread is abandoned and cannot block the exit)."""
    results: list = [None] * len(tasks)

    def runner(i, fn):
        try:
            results[i] = fn()
        except Exception as ex:  # run_source / run_feed already catch; this is a last resort
            results[i] = ([], f"  task {i}: FAILED ({ex})")

    threads = [threading.Thread(target=runner, args=(i, fn), daemon=True) for i, fn in enumerate(tasks)]
    for t in threads:
        t.start()
    end = time.monotonic() + seconds
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return results


def fetch_all(cfg: dict, log=print) -> list[Job]:
    """Runs every enabled source concurrently (they are I/O bound) and merges results in config order,
    so de-duplication downstream stays deterministic. One broken source never stops the run."""
    if cfg.get("focus_places"):
        set_focus(cfg["focus_places"])
    terms = cfg.get("search_terms", [])
    extra = {"workable": cfg.get("workable_searches"), "company_boards": cfg.get("company_boards"),
             "jobs_ac_uk": cfg.get("jobs_ac_uk_queries"), "wp_search": cfg.get("opportunity_search"),
             "adzuna": cfg.get("adzuna"), "devpost": cfg.get("devpost"), "curated": cfg.get("curated"),
             "gdg_events": cfg.get("gdg_events"), "alignerr": cfg.get("alignerr"), "jooble": cfg.get("jooble"),
             "reed": cfg.get("reed"), "keejob": cfg.get("keejob"), "remjobs": cfg.get("remjobs")}
    names = [n for n in cfg.get("sources", list(SOURCES)) if n in SOURCES]
    feeds = list(cfg.get("rss_feeds", []))

    def run_source(name):
        t0 = time.perf_counter()
        try:
            got = SOURCES[name](terms, extra[name]) if name in extra else SOURCES[name](terms)
            return got, f"  {name}: {len(got)} ({time.perf_counter() - t0:.0f}s)"
        except Exception as ex:
            return [], f"  {name}: FAILED ({ex})"

    def run_feed(feed):
        try:
            return rss([feed]), None
        except Exception as ex:
            return [], f"  rss {feed}: FAILED ({ex})"

    deadline = float(cfg.get("fetch_deadline_seconds", 900))
    tasks = [(lambda n=n: run_source(n)) for n in names] + [(lambda f=f: run_feed(f)) for f in feeds]
    labels = names + [f"rss {f}" for f in feeds]
    done = run_with_deadline(tasks, deadline)
    results, feed_results = [], []
    for i, res in enumerate(done):
        if res is None:
            res = ([], f"  {labels[i]}: TIMED OUT after {deadline:.0f}s (skipped this run)")
        (results if i < len(names) else feed_results).append(res)
    jobs: list[Job] = []
    for got, line in results:
        log(line)
        jobs += got
    n_rss = 0
    for got, err in feed_results:
        if err:
            log(err)
        n_rss += len(got)
        jobs += got
    log(f"  rss feeds: {n_rss}")
    for j in jobs:  # some boards double-escape titles ("&amp;")
        j.title = html.unescape(html.unescape(j.title)).strip()
        j.company = html.unescape(j.company or "").strip()
    return jobs
