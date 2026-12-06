"""🔎 Search anything (Flous v2, phase 2): "paid AI conferences 2027", "AI master's scholarships for Tunisians",
"work in Bali"...

  1. Plan: the free AI turns the request into a type (job / fellowship / scholarship / conference / mobility)
     and a set of search queries.
  2. Find: a web search engine (Tavily, if TAVILY_API_KEY is set: free, 1,000 searches a month), plus trusted
     opportunity sites (WordPress search) and remote-job APIs. No key needed for those.
  3. Read: opens every candidate page and, for opportunity blogs, the OFFICIAL page they link to.
  4. Verify: the AI pulls out deadline, Tunisia eligibility, funding item by item, fees and the apply link, and must
     quote the page for each. A quote that is not really on the page is thrown away (UNKNOWN, never YES).
  5. Results are saved encrypted (state/searches.enc) and shown on the dashboard's Search page, grouped into
     verified / needs checking / rejected, ready to track or prepare.

Run by the "search" GitHub workflow:  python -m agent.search "<request, plain or encrypted by the dashboard>"
The dashboard encrypts the request first, so nothing readable appears on the public repo.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html as htmlmod
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse, urljoin

import requests
import yaml
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import llm, opportunity, profile, secure

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (compatible; Flous opportunity search)"}
MAX_PAGES = 32
KEEP_SEARCHES = 25
SKIP_HOSTS = re.compile(r"facebook\.|twitter\.|x\.com|linkedin\.com/(shareArticle|sharing)|whatsapp|t\.me|pinterest|"
                        r"instagram|youtube|reddit\.com|mailto:|wa\.me|telegram|google\.com/(search|url)|"
                        r"remjobs\.works", re.I)
KIND = {"job": "job", "fellowship": "fellowship", "scholarship": "fellowship", "conference": "event", "mobility": "job"}


# ---- the request is encrypted in the browser with a key only the dashboard and this job know ------------------

def search_key(password: str | None = None) -> bytes:
    """A key just for search requests, derived from the dashboard password (never the password itself)."""
    base = secure._key(password or secure.password(), secure.site_salt())
    return hmac.new(base, b"flous-search-v1", hashlib.sha256).digest()


def decode_request(raw: str) -> str:
    """The dashboard sends {"iv": ..., "ct": ...} (AES-GCM, base64). Plain text also works (typed by hand)."""
    raw = (raw or "").strip()
    try:
        blob = json.loads(base64.b64decode(raw, validate=True))
        pt = AESGCM(search_key()).decrypt(base64.b64decode(blob["iv"]), base64.b64decode(blob["ct"]), None)
        return pt.decode("utf-8").strip()
    except Exception:
        return raw


# ---- 1. plan ------------------------------------------------------------------------------------------------

PLAN_PROMPT = """You plan a thorough web search for one person: Dorra, a Tunisian computer-science graduate living in
Sousse (engineering student, PayPal Europe operations experience, AI/ML internships). She wants to earn in EUR/USD
and get abroad. Never suggest anything she must pay for.

Her request: "{q}"
Today: {today}

Return ONLY JSON:
{{"type": one of "job", "fellowship", "scholarship", "conference", "mobility",
  "title": "<the request rewritten as a short, clear title>",
  "web_queries": [6 to 8 precise web search queries that find OFFICIAL pages (organisers, universities, governments,
                  employers), with the year when relevant, and at least two that mention Tunisia, Africa or
                  international applicants],
  "site_keywords": [2 to 4 short keyword phrases (1-3 words) for searching opportunity blogs],
  "must": "<one sentence: what a result must offer to count, e.g. 'travel and accommodation paid'>"}}"""


def plan(q: str, today: str) -> dict:
    base = {"type": opportunity.opp_type({"title": q}), "title": q, "web_queries": [q], "site_keywords": [q], "must": ""}
    if not llm.available():
        return base
    try:
        p = llm.ask_json(PLAN_PROMPT.format(q=q.replace('"', "'"), today=today), temperature=0.3)
    except Exception as ex:
        print(f"  planning failed ({ex}): searching the request as typed")
        return base
    if not isinstance(p, dict):
        return base
    typ = p.get("type") if p.get("type") in opportunity.TYPES else base["type"]
    wq = [str(x) for x in p.get("web_queries") or [] if str(x).strip()][:8] or [q]
    kw = [str(x) for x in p.get("site_keywords") or [] if str(x).strip()][:4] or [q]
    return {"type": typ, "title": str(p.get("title") or q)[:120], "web_queries": wq, "site_keywords": kw,
            "must": str(p.get("must") or "")[:200]}


# ---- 2. find --------------------------------------------------------------------------------------------------

def tavily(queries: list[str]) -> list[dict]:
    key = os.getenv("TAVILY_API_KEY", "")
    if not key:
        return []
    out = []
    for q in queries:
        try:
            r = requests.post("https://api.tavily.com/search", timeout=40,
                              headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                              json={"query": q, "max_results": 6, "search_depth": "basic"})
            r.raise_for_status()
            out += [{"url": x.get("url", ""), "title": x.get("title", ""), "via": "web"} for x in r.json().get("results", [])]
        except Exception as ex:
            print(f"  web search failed for one query: {ex}")
    return out


def opportunity_sites(keywords: list[str], sites: list[str]) -> list[dict]:
    """Trusted opportunity blogs (WordPress search): free, no key. Keeps the post HTML to find the official link."""
    from .sources import pmap

    def one(site_kw):
        site, kw = site_kw
        try:
            r = requests.get(site.rstrip("/") + "/wp-json/wp/v2/posts", headers=UA, timeout=25,
                             params={"search": kw, "per_page": 6, "_fields": "link,date,title,content"})
            posts = r.json() if r.ok else []
        except Exception:
            posts = []
        return [{"url": p.get("link", ""), "title": htmlmod.unescape(re.sub(r"<[^>]+>", "", (p.get("title") or {}).get("rendered", ""))),
                 "html": (p.get("content") or {}).get("rendered", ""), "via": urlparse(site).netloc.replace("www.", "")}
                for p in posts if isinstance(p, dict)] if isinstance(posts, list) else []

    pairs = [(s, k) for k in keywords for s in sites]
    return [x for batch in pmap(one, pairs, workers=8) for x in batch]


def remote_jobs(keywords: list[str]) -> list[dict]:
    """Remotive's free public API (remote jobs only)."""
    out = []
    for kw in keywords[:3]:
        try:
            r = requests.get("https://remotive.com/api/remote-jobs", params={"search": kw, "limit": 8}, headers=UA, timeout=25)
            jobs = r.json().get("jobs", []) if r.ok else []
        except Exception:
            jobs = []
        out += [{"url": j.get("url", ""), "title": j.get("title", ""), "company": j.get("company_name", ""),
                 "html": j.get("description", ""), "location": j.get("candidate_required_location", ""),
                 "salary": j.get("salary", ""), "via": "Remotive"} for j in jobs]
    return out


ROUNDUP = re.compile(r"^\s*\d+\s|currently open|closing soon|\bjobs?\b.*opportunities|opportunities (for|in) \w+ \d{4}$|"
                     r"\b(list of|top \d+|best \d+|how to|tips|guide|ways to|mistakes)\b", re.I)
STOP = {"the", "and", "for", "with", "in", "of", "to", "a", "an", "on", "at", "or", "open", "paid", "fully", "funded"}


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(w) > 1 and w not in STOP}


def shortlist(cands: list[dict], q: str, p: dict, n: int = MAX_PAGES) -> list[dict]:
    """The pages worth opening: no round-up lists, one page per opportunity, best title matches first
    (web results keep their search-engine order)."""
    want = _words(" ".join([q, p.get("title", ""), *p.get("site_keywords", [])]))
    seen, scored = set(), []
    for i, c in enumerate(cands):
        title = c.get("title", "")
        if ROUNDUP.search(title):
            continue
        key = " ".join(sorted(_words(re.sub(r"\(.*?\)|\b20\d\d\b|fully funded|funded", "", title, flags=re.I))))
        if key and key in seen:
            continue
        seen.add(key)
        overlap = len(want & _words(title))
        scored.append((c.get("via") == "web", overlap, -i, c))
    scored.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    return [c for *_, c in scored[:n]]


# ---- 3. read --------------------------------------------------------------------------------------------------

def page_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header)\b.*?</\1>", " ", markup or "")
    markup = re.sub(r"(?i)<(br|/p|/li|/h\d|/div|/tr)[^>]*>", "\n", markup)
    text = htmlmod.unescape(re.sub(r"<[^>]+>", " ", markup))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def fetch(url: str) -> tuple[str, str]:
    """(final url, html) or ("", "") for anything that is not a readable web page."""
    try:
        r = requests.get(url, headers=UA, timeout=20, stream=True)
        if not r.ok or "html" not in r.headers.get("content-type", "html"):
            return "", ""
        body = r.raw.read(1_500_000, decode_content=True).decode(r.encoding or "utf-8", errors="replace")
        return r.url, body
    except Exception:
        return "", ""


OFFICIAL_LABEL = re.compile(r"apply|official|website|more (info|information|details)|click here|register|"
                            r"application (form|portal)|call for|learn more|visit", re.I)


def official_link(blog_url: str, markup: str) -> str:
    """Opportunity blogs repeat an offer; the real one is the 'Apply / Official website' link to another site."""
    host = urlparse(blog_url).netloc
    for href, label in re.findall(r'<a\b[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', markup or "", re.S | re.I):
        url = urljoin(blog_url, htmlmod.unescape(href))
        if (url.startswith("http") and urlparse(url).netloc != host and not SKIP_HOSTS.search(url)
                and OFFICIAL_LABEL.search(re.sub(r"<[^>]+>", " ", label))):
            return url
    return ""


def read(c: dict) -> dict | None:
    """Opens a candidate: the official page first (when a blog points to one), keeping the blog text as backup."""
    url = c.get("url", "")
    if not url or SKIP_HOSTS.search(url):
        return None
    blog_html = c.get("html") or ""
    final, page = (url, blog_html) if blog_html else fetch(url)
    if not page:
        return None
    official = official_link(final, page) if c.get("via") not in ("web", "Remotive") else ""
    off_url, off_html = fetch(official) if official else ("", "")
    texts = [t for t in (page_text(off_html), page_text(page)) if t]
    return {**c, "url": final, "official": off_url, "text": "\n\n---\n\n".join(texts)[:12000]}


# ---- 4. verify ------------------------------------------------------------------------------------------------

EXTRACT_PROMPT = """You check opportunities for Dorra (Tunisian, lives in Sousse, CS graduate and engineering student,
PayPal Europe operations experience, AI/ML internships, English C1, French advanced). Her request: "{q}".
A result must be: {must}

For EACH page below return what the page itself says. COPY QUOTES WORD FOR WORD from the page text (they are
checked: an invented or reworded quote is thrown away). Use "" when the page does not say it. Never guess.

{items}

Return ONLY JSON: {{"results": [{{"i": <page number>,
 "relevant": true if this page is ONE specific, real, still-open opportunity matching her request (false for lists,
             news, advice articles, expired calls, or things she must pay for). ALSO false when it does not fit HER:
             requires a PhD, a master's or several years of senior experience she does not have (postdoc, senior
             scholar, professor), or is in an unrelated field (her fields: AI, computer science, data, software,
             fintech, tech operations; general leadership / youth / innovation programmes are fine),
 "score": 0-100 (how well it fits her request and profile),
 "title": "<official name of the opportunity>", "organiser": "<organisation running it>",
 "type": one of "job", "fellowship", "scholarship", "conference", "mobility",
 "deadline": "<YYYY-MM-DD or ''>", "location": "<where it takes place, or 'Remote'>",
 "tunisia": "yes" | "no" | "unknown" (can someone from / living in Tunisia apply?),
 "tunisia_quote": "<exact sentence about who may apply / nationalities / locations, or ''>",
 "funding": {{"tuition": {{"status": "covered"|"partial"|"no"|"unknown", "quote": "<exact sentence or ''>"}},
             "travel": {{...}}, "accommodation": {{...}}, "stipend": {{...}}, "visa": {{...}}, "insurance": {{...}}}},
 "fee_quote": "<exact sentence if she must pay any application / registration / participation fee, else ''>",
 "pay": "<salary or stipend exactly as written, or ''>",
 "apply_url": "<the official apply / application link found on the page, or ''>",
 "summary": "<2 sentences: what it is and why it fits or not>"}}]}}"""


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", htmlmod.unescape(s or "")).lower().strip()


# the AI sometimes copies "There is no application fee" / "Participation is free" into the fee field
NOT_A_FEE = re.compile(r"\b(free|no|not|waived|without|none)\b", re.I)
COVER_WORDS = re.compile(r"covered|covers|cover|paid|pays|funded|funding|includes?|included|provided|reimburs", re.I)


def on_page(quote: str, text: str) -> bool:
    """A quote counts only if it is really on the page (ignoring punctuation, case and spacing)."""
    q = _norm(quote)
    return len(q) >= 12 and q in _norm(text)


def on_page_item(quote: str, text: str) -> bool:
    """Funding items are often a short list ("Accommodation", "Visa cost") under "all expenses are covered":
    a short quote counts only when such a sentence comes right before it on the page."""
    q, t = _norm(quote), _norm(text)
    if len(q) >= 25 and q in t:
        return True
    if len(q) < 4:
        return False
    i = t.find(q)
    while i >= 0:
        if COVER_WORDS.search(t[max(0, i - 300):i]):
            return True
        i = t.find(q, i + 1)
    return False


def verify(q: str, must: str, pages: list[dict], batch: int = 4) -> list[dict]:
    out = []
    for i in range(0, len(pages), batch):
        part = pages[i:i + batch]
        items = "\n\n".join(f"=== PAGE {n} === {p['url']}\n{p['text'][:7000]}" for n, p in enumerate(part))
        try:
            ans = llm.ask_json(EXTRACT_PROMPT.format(q=q.replace('"', "'"), must=must or "what she asked for", items=items),
                               temperature=0.1)
            res = ans.get("results", []) if isinstance(ans, dict) else ans
        except Exception as ex:
            print(f"  reading batch failed: {ex}")
            continue
        for x in res if isinstance(res, list) else []:
            try:
                p = part[int(x.get("i"))]
            except (TypeError, ValueError, IndexError):
                continue
            out.append(record(x, p))
    return out


def record(x: dict, p: dict) -> dict:
    """A dashboard listing built from the AI's reading, keeping only the quotes that are really on the page."""
    text = p["text"]
    typ = x.get("type") if x.get("type") in opportunity.TYPES else "job"
    tn_quote = str(x.get("tunisia_quote") or "")
    elig = ({"tunisia": x.get("tunisia"), "quote": tn_quote, "source": "page (read by AI)"}
            if x.get("tunisia") in ("yes", "no") and on_page(tn_quote, text) else None)
    fund = {}
    for k, v in (x.get("funding") or {}).items():
        if isinstance(v, dict) and v.get("status") in ("covered", "partial", "no") and on_page_item(str(v.get("quote", "")), text):
            fund[k] = {"status": v["status"], "quote": str(v["quote"])[:300]}
    fee = str(x.get("fee_quote") or "")
    apply_url = str(x.get("apply_url") or "")
    if not apply_url.startswith("http") or SKIP_HOSTS.search(apply_url):
        apply_url = ""
    url = apply_url or p.get("official") or p["url"]
    deadline = str(x.get("deadline") or "")
    return {
        "id": "s-" + hashlib.sha256(url.encode()).hexdigest()[:14],
        "title": str(x.get("title") or p.get("title") or "")[:200], "company": str(x.get("organiser") or p.get("company") or "")[:120],
        "url": url, "via": p["url"], "source": "Search · " + str(p.get("via") or urlparse(p["url"]).netloc),
        "type": typ, "kind": KIND[typ], "mode": "remote" if re.search(r"remote|online|virtual", str(x.get("location", "")), re.I) else "onsite",
        "location": str(x.get("location") or p.get("location") or "")[:160], "salary": str(x.get("pay") or p.get("salary") or "")[:80],
        "deadline": deadline if re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline) else "",
        "description": text[:6000], "summary": str(x.get("summary") or "")[:400],
        "score": max(0, min(100, int(x.get("score") or 0))) if str(x.get("score", "")).isdigit() else 0,
        "relevant": bool(x.get("relevant")), "ats": 0, "fit": "", "matched": [], "missing": [], "employment": "",
        "ai_elig": elig, "ai_funding": fund, "ai_fee": fee if on_page(fee, text) and not NOT_A_FEE.search(fee) else "",
        "found": datetime.now(UTC).isoformat(),
    }


# ---- 5. run + store -------------------------------------------------------------------------------------------

def run(raw: str, cfg: dict | None = None, today: str | None = None, fixed_plan: dict | None = None) -> dict:
    """fixed_plan: a ready plan (scheduled discovery, from config.yaml): skips the AI planning step."""
    cfg = cfg or yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    today = today or datetime.now(UTC).date().isoformat()
    q = decode_request(raw)[:300]
    if not q:
        raise SystemExit("empty search")
    print("Search received (the request itself is not printed: the repository is public)")
    p = {"title": q, "must": "", **fixed_plan} if fixed_plan else plan(q, today)
    print(f"Plan: type {p['type']}, {len(p['web_queries'])} web queries, {len(p['site_keywords'])} site keywords")
    sites = (cfg.get("opportunity_search") or {}).get("sites", [])
    cands = tavily(p["web_queries"])
    web = len(cands)
    if p["type"] in ("job", "mobility"):
        cands += remote_jobs(p["site_keywords"])
    if p["type"] != "job" or not cands:
        cands += opportunity_sites(p["site_keywords"], sites)
    seen, uniq = set(), []
    for c in cands:
        key = (c.get("url") or "").split("#")[0].rstrip("/")
        if key and key not in seen:
            seen.add(key)
            uniq.append(c)
    print(f"Found {len(uniq)} candidate pages ({web} from the web search engine"
          f"{'' if os.getenv('TAVILY_API_KEY') else ': not set up, trusted sites only'})")
    from .sources import pmap
    pages = [x for x in pmap(read, shortlist(uniq, q, p), workers=8) if x and len(x["text"]) > 300]
    print(f"Read {len(pages)} pages")
    rows = verify(q, p["must"], pages) if llm.available() else []
    keep = [r for r in rows if r["relevant"]]
    dropped = [{"title": r["title"], "url": r["url"], "why": "Not a specific open opportunity for this request"}
               for r in rows if not r["relevant"]]
    keep.sort(key=lambda r: r["score"], reverse=True)
    uniq_rows, ids, names = [], set(), []
    for r in keep:   # one result per opportunity, even when two blogs posted it
        name = " ".join(sorted(_words(re.sub(r"\b(20\d\d|\d+(st|nd|rd|th))\b|\(.*?\)", "", r["title"], flags=re.I))))
        words = set(name.split())
        same = any(len(w) >= 2 and (w <= words or words <= w) for w in names)   # "CRASSH Visiting Fellowships" ~ longer
        if r["id"] not in ids and name not in ids and not same:
            ids.update({r["id"], name})
            names.append(words)
            uniq_rows.append(r)
    sid = "q-" + hashlib.sha256(f"{q}{datetime.now(UTC).isoformat()}".encode()).hexdigest()[:10]
    for r in uniq_rows:
        r["search"] = sid
    return {"id": sid, "q": q, "title": p["title"], "type": p["type"], "must": p["must"], "at": datetime.now(UTC).isoformat(),
            "web": bool(os.getenv("TAVILY_API_KEY")), "pages": len(pages), "results": uniq_rows, "dropped": dropped[:30]}


def main() -> None:
    from . import dashboard, gmail, telegram
    from .main import load_env
    from .match import find_cv, load_cv
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    load_env()
    raw = sys.argv[1] if len(sys.argv) > 1 else os.getenv("SEARCH_REQUEST", "")
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    profile.for_ai()
    s = run(raw, cfg)
    searches = dashboard.load_searches()
    mine = [s] + [x for x in searches if x.get("id") != s["id"] and not x.get("auto")]
    searches = mine[:KEEP_SEARCHES] + [x for x in searches if x.get("auto")]   # watched categories are never pushed out
    dashboard.save_searches(searches)
    n = len(s["results"])
    print(f"Search done: {n} results kept, {len(s['dropped'])} dropped")
    if dashboard.enabled():
        listings = dashboard.load()
        out = dashboard.build(listings, load_cv(find_cv(ROOT / "cv")), cfg, gmail.load_responses())
        print(f"Dashboard rebuilt -> {out}")
    if telegram.configured():
        url = os.getenv("DASHBOARD_URL", "")
        telegram.try_send_text(f"🔎 Your search “{s['title']}” is ready: {n} result{'s' if n != 1 else ''} to look at.",
                               url=(url + "#search") if url else None, button="🔎 Open results")


if __name__ == "__main__":
    main()
