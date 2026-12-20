"""Keeps every match (encrypted) and builds the password-protected dashboard website."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, UTC
from pathlib import Path

import yaml

from . import describe, enrich, opportunity, profile, resume, screen, search, secure, tailor, writing
from .sources import Job

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "listings.enc"
SEARCHES = ROOT / "state" / "searches.enc"
SITE = ROOT / "site"
TEMPLATE = Path(__file__).with_name("dashboard_template.html")
STATIC = Path(__file__).with_name("static")
RESUME_JS = ROOT / "extension" / "resume.js"   # the LaTeX-style CV/letter PDF writer, shared with the extension
KEEP_DAYS = 60
MAX_LISTINGS = 400


def enabled() -> bool:
    return bool(os.getenv("DASHBOARD_PASSWORD"))


# Categories that were renamed in config.yaml: stored listings move to the new name automatically.
RENAMED = {"⚙️ Tech support, back office & ticketing": "🛠️ Technical & product support",
           "⚙️ Technical support, ops & QA": "🛠️ Technical & product support"}


def load() -> dict[str, dict]:
    if not STORE.exists():
        return {}
    rows = json.loads(secure.decrypt(json.loads(STORE.read_text(encoding="utf-8")), secure.password()))
    for r in rows.values():
        r["category"] = RENAMED.get(r.get("category", ""), r.get("category", ""))
        r["type"] = opportunity.opp_type(r)   # v2: every listing has a type (job, fellowship, scholarship, ...)
    return rows


def save(listings: dict[str, dict]) -> None:
    cutoff = (datetime.now(UTC) - timedelta(days=KEEP_DAYS)).isoformat()
    keep = {k: v for k, v in listings.items() if v.get("found", "") >= cutoff}
    keep = dict(sorted(keep.items(), key=lambda kv: kv[1].get("found", ""), reverse=True)[:MAX_LISTINGS])
    STORE.parent.mkdir(exist_ok=True)
    blob = secure.encrypt(json.dumps(keep, ensure_ascii=False).encode("utf-8"), secure.password())
    STORE.write_text(json.dumps(blob), encoding="utf-8")


def load_searches(path: Path = SEARCHES) -> list[dict]:
    """Saved Search-page results (newest first). On GitHub, the newest copy on main is used: a search may have
    finished while this run was working."""
    import shutil
    import subprocess
    git = shutil.which("git") or "git"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if os.getenv("GITHUB_ACTIONS") and path == SEARCHES:
        try:
            subprocess.run([git, "fetch", "-q", "origin", "main"], cwd=ROOT, timeout=60, check=True)  # noqa: S603 - fixed arguments
            remote = subprocess.run([git, "show", "origin/main:state/searches.enc"], cwd=ROOT, timeout=30,  # noqa: S603
                                    capture_output=True, text=True)
            if remote.returncode == 0 and remote.stdout.strip():
                text = remote.stdout
        except Exception as ex:
            print(f"  could not refresh saved searches: {ex}")
    if not text.strip():
        return []
    try:
        return json.loads(secure.decrypt(json.loads(text), secure.password()))
    except Exception as ex:
        print(f"  saved searches unreadable: {ex}")
        return []


def save_searches(rows: list[dict], path: Path = SEARCHES) -> None:
    path.parent.mkdir(exist_ok=True)
    blob = secure.encrypt(json.dumps(rows, ensure_ascii=False).encode("utf-8"), secure.password())
    path.write_text(json.dumps(blob), encoding="utf-8")


def search_rows(searches: list[dict], listings: dict) -> list[dict]:
    """Search results as dashboard listings (a result already on the board is shown once, from the board)."""
    out, ids = [], set(listings)
    for s in searches:
        for r in s.get("results", []):
            if r.get("id") not in ids:
                ids.add(r["id"])
                out.append(dict(r))
    return out


def record(j: Job, ai: dict | None) -> dict:
    r = {
        "id": j.id, "title": j.title, "company": j.company, "url": j.url, "category": j.category, "fit": j.fit,
        "kind": j.kind, "mode": j.work_mode, "employment": j.employment, "location": j.location,
        "source": j.source, "salary": j.salary, "posted": j.posted.isoformat() if j.posted else "",
        "score": j.score, "ats": j.ats, "matched": j.matched[:20], "missing": j.missing[:20],
        "description": j.description[:6000],
        "found": datetime.now(UTC).isoformat(),
    }
    if getattr(j, "check", None):
        r["check"] = j.check
    # set by direct.py when a RemJobs link was replaced, and by describe.py when the full posting was read
    for k in ("via", "link_how", "link_checked", "desc_from", "desc_checked", "desc_url", "employer_location"):
        if getattr(j, k, None):
            r[k] = getattr(j, k)
    if ai:
        r["ai"] = {k: ai.get(k) for k in ("fit_summary", "ats_score_estimate", "keywords_to_add", "skill_gaps",
                                          "tailored_headline", "tailored_summary", "tailored_skills",
                                          "tailored_bullets", "boost_tips", "cover_letter", "key_requirements",
                                          "deadline", "salary_or_funding", "screening_answers", "ats_cv",
                                          "plan", "stories_used", "checks", "master", "ready", "student_ok", "fact_checked", "struck",
                                          "doubts")}
        r["ai"]["profile_v"] = profile.current_version()   # which profile version this kit was written from
    else:
        r["tips"] = tailor.basic_tips(j)
    return r


def upsert(listings: dict, new: dict) -> None:
    old = listings.get(new["id"])
    if old:
        new["found"] = old.get("found", new["found"])
        if "ai" not in new and "ai" in old:
            new["ai"] = old["ai"]
        if old.get("also") and not new.get("also"):   # links to the same job on other sites
            new["also"] = old["also"]
        if old.get("desc_from") and not new.get("desc_from"):   # never go back to a title-only text
            for k in ("description", "desc_from", "desc_checked", "desc_url", "employer_location"):
                new[k] = old.get(k, "")
    listings[new["id"]] = new


def _dupe_key(r: dict) -> tuple[str, str]:
    title = " ".join(r.get("title", "").lower().replace("(", " ").replace(")", " ").split())
    return title, (r.get("company") or "").lower()


def _unique(rows: list[dict]) -> list[dict]:
    """The same post often appears on two opportunity sites: show it once (keep the one with an apply kit).
    Keeps the input order."""
    best: dict = {}
    for r in rows:
        k = _dupe_key(r)
        if k not in best or ("ai" in r and "ai" not in best[k]):
            best[k] = r
    for r in rows:   # the copies' links stay on the one shown
        b = best[_dupe_key(r)]
        if b is not r and r.get("url") and r["url"] != b.get("url") and r["url"] not in {a.get("url") for a in b.get("also") or []}:
            b["also"] = [*(b.get("also") or []), {"source": r.get("source", ""), "url": r["url"], "title": r.get("title", "")}]
    return [r for r in rows if best[_dupe_key(r)] is r]


# Only the page's own inline script may run (pinned by hash); data can only be sent to Gemini and your Apps Script.
# The Search page's instant search also reads the opportunity sites, two job boards and (optional) Tavily straight from the page.
CSP = ("default-src 'none'; script-src {script}; style-src 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self' data:; connect-src https://generativelanguage.googleapis.com https://api.github.com https://script.google.com "
       "https://api.tavily.com https://remotive.com https://jobicy.com{sites} "
       "https://script.googleusercontent.com; base-uri 'none'; form-action 'none'; object-src 'none'; "
       "frame-src 'none'; worker-src 'none'; manifest-src 'self'")
_SCRIPT = re.compile(r"<script>(.*?)</script>", re.S)


def with_csp(html: str, sites: list[str] | None = None) -> str:
    """Fills the CSP meta tag with the SHA-256 of every inline <script> (after the payload is in place)."""
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode("utf-8")).digest()).decode() + "'"
                      for m in _SCRIPT.finditer(html))
    origins = "".join(" " + s.rstrip("/") for s in (sites or []) if re.fullmatch(r"https://[\w.-]+/?", s))
    return html.replace("__CSP__", CSP.format(script=hashes or "'none'", sites=origins), 1)


def ranked(rows: list[dict], bonus: dict | None = None) -> list[dict]:
    """Adds "thin" (title only) and "bal", the ranking score behind "Top priority for me": the agreed priority, minus a
    little when eligibility is not proven or there is no real description, balanced so that one company or one kind of
    work cannot fill the top (screen.balance)."""
    scored = []
    for r in rows:
        chk = r.get("check") or {}
        base = chk.get("priority", r.get("priority") or chk.get("chance", 0) * 0.6) + (bonus or {}).get(chk.get("family"), 0)
        r["thin"] = describe.is_thin(r)
        r["group"] = opportunity.group(r)
        if opportunity.opp_type(r) == "job":
            base -= (6 if (r.get("elig") or {}).get("tunisia") not in ("yes", "relocation") else 0) + (8 if r["thin"] else 0)
        scored.append((r.get("company", ""), chk.get("family") or r.get("type", ""), base))
    for r, b in zip(rows, screen.balance(scored), strict=True):
        r["bal"] = b
    return rows


def build(listings: dict, cv_text: str, cfg: dict, responses: list | None = None, searches: list | None = None) -> Path:
    applicant_file = ROOT / "cv" / "applicant.yaml"
    applicant = yaml.safe_load(applicant_file.read_text(encoding="utf-8")) if applicant_file.exists() else {}
    today = datetime.now(UTC).date().isoformat()
    searches = load_searches() if searches is None else searches
    found = [opportunity.apply(enrich.apply(r), today) for r in search_rows(searches, listings)]
    sites = [s for s in (cfg.get("opportunity_search") or {}).get("sites", []) if s.startswith("https://")]
    payload = {
        "generated": datetime.now(UTC).isoformat(),
        "listings": ranked(_unique([opportunity.apply(enrich.apply(dict(r)), today) for r in sorted(listings.values(), key=lambda r: r.get("found", ""), reverse=True)]) + found, cfg.get("family_bonus")),
        "responses": responses or [],
        "categories": [c["name"] for c in cfg.get("categories", [])],
        "types": opportunity.TYPES,
        "searches": [{k: s.get(k) for k in ("id", "q", "title", "type", "must", "at", "web", "pages", "dropped")}
                     | {"results": [r["id"] for r in s.get("results", [])]} for s in searches],
        # Search page: requests are encrypted with this key before they reach the public repo
        "search_key": base64.b64encode(search.search_key()).decode() if os.getenv("DASHBOARD_PASSWORD") else "",
        "dispatch": ({"repo": os.environ["GITHUB_REPOSITORY"], "token": os.environ["SEARCH_TOKEN"]}
                     if os.getenv("SEARCH_TOKEN") and os.getenv("GITHUB_REPOSITORY") else None),
        "repo": os.getenv("GITHUB_REPOSITORY", "dorablg/job-agent"),
        # instant search (runs in the page): where to look and the same prompts as the GitHub search
        "opp_sites": sites,
        "search_prompts": {"plan": search.PLAN_PROMPT, "extract": search.EXTRACT_PROMPT},
        "tavily_key": os.getenv("TAVILY_API_KEY", ""),
        "living_profile": profile.for_dashboard(),
        # phase 4 writing engine: master CVs, letter strategies and the claim checker's rules
        "writing": writing.for_dashboard(profile.pending(profile.load()), cfg.get("profile", "") or profile.for_ai()[0]),
        "applicant": applicant or {},
        "cv": cv_text[:12000],
        # the 3 master CVs built from cv/profile.yaml's resume section (LaTeX-style PDF when a posting has no tailored CV)
        "base_cvs": resume.base_cvs(applicant or {}),
        # her exact work / education history for application forms (the extension's autofill)
        "history": resume.history(),
        "profile": cfg.get("profile", ""),
        "prompt": tailor.PROMPT,
        "student_rules": {c["name"]: tailor.student_rule(c["name"], cfg) for c in cfg.get("categories", [])},
        "student_no": tailor.STUDENT_NO,
        "student_yes": tailor.STUDENT_YES,
        "kind_notes": tailor.KIND_NOTES,
        # lets the page write cover letters on demand; only readable after entering the password
        "gemini_key": os.getenv("GEMINI_API_KEY", ""),
        # applications database (Google Sheet) through the user's own Apps Script bridge; inside the encrypted blob
        "db": ({"url": os.environ["GMAIL_WEBAPP_URL"], "key": os.environ["GMAIL_WEBAPP_KEY"]}
               if os.getenv("GMAIL_WEBAPP_URL", "").startswith("https://") and os.getenv("GMAIL_WEBAPP_KEY") else None),
    }
    blob = secure.encrypt(json.dumps(payload, ensure_ascii=False).encode("utf-8"), secure.password(), salt=secure.site_salt())
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__RESUME_JS__*/", RESUME_JS.read_text(encoding="utf-8"), 1)
    html = with_csp(html.replace("__PAYLOAD__", json.dumps(blob)), sites)
    SITE.mkdir(exist_ok=True)
    out = SITE / "index.html"
    out.write_text(html, encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    for f in STATIC.iterdir():  # phone app: manifest + icons ("Add to Home screen")
        if f.is_file():
            (SITE / f.name).write_bytes(f.read_bytes())
    return out
