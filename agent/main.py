"""Job agent: fetch -> filter -> score (ATS) -> AI screening -> tailor CV + cover letter -> Telegram + dashboard.

Usage:
  python -m agent.main                 # normal run (what the scheduler calls)
  python -m agent.main --dry-run       # print matches, send nothing, don't mark as seen
  python -m agent.main --chat-id       # find your Telegram chat id during setup
  python -m agent.main --test-telegram # send a test message
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import time
from collections import Counter
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import yaml

from . import dashboard, describe, direct, enrich, gmail, llm, profile, reminders, resume, screen, sources, tailor, telegram
from .match import find_cv, from_tunisia, load_cv, score_jobs, title_excluded, unpaid, written_in
from .sources import Job, fetch_all

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "seen.json"
OUT = ROOT / "output"
KIND_ICON = {"job": "💼", "internship": "🎓", "fellowship": "🌍", "event": "✈️"}
FIT_RANK = {"Excellent": 3, "Very good": 2, "Good": 1}
SEEN_DAYS = 90


def load_env() -> None:
    """Reads KEY=VALUE lines from .env (local runs). Real environment variables always win."""
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@contextmanager
def phase(name: str):
    t0 = time.perf_counter()
    yield
    print(f"[{name}: {time.perf_counter() - t0:.1f}s]", flush=True)


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


# ---------------------------------------------------------------- seen-state (no duplicate alerts)
# Raise when the matching rules change a lot: every posting is looked at again (old "not a match" verdicts are forgotten).
RULES = "9999-rules-2026-12-06"   # stored as a value that never expires in save_seen


def load_seen() -> dict:
    seen = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    return seen if seen.get("_rules") == RULES else {"_rules": RULES}


def save_seen(seen: dict) -> None:
    cutoff = (datetime.now(UTC) - timedelta(days=SEEN_DAYS)).isoformat()
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(seen, indent=0, sort_keys=True), encoding="utf-8")


def dedupe_key(j: Job) -> str:
    return f"{j.title.lower().strip()}|{j.company.lower().strip()}"


def new_jobs(jobs: list[Job], seen: dict) -> list[Job]:
    """Postings never alerted before, one per (title, company)."""
    fresh, keys = [], set()
    for j in jobs:
        k = dedupe_key(j)
        if j.id in seen or k in seen or k in keys:
            continue
        keys.add(k)
        fresh.append(j)
    return fresh


def deadline_passed(j: Job, today: str) -> bool:
    dl = enrich.deadline_strict(j.description)
    return bool(dl) and dl < today


# ---------------------------------------------------------------- Telegram card
def format_card(j: Job, ai: dict | None) -> str:
    e = telegram.esc
    lines = [
        f"<b>{e(j.category or KIND_ICON.get(j.kind, '💼'))}</b>",
        f"<b>{e(j.title)}</b>",
        (f"🏢 {e(j.company)}  ·  " if j.company else "") + f"📍 {e(j.location or 'n/a')}  ·  {e(j.work_mode)}"
        + (f"  ·  ⏱ {e(j.employment)}" if j.employment else ""),
        f"🎯 Match <b>{j.score:.0f}/100</b>"
        + (f"  ·  ATS keywords <b>{j.ats:.0f}%</b>" if j.kind != "fellowship" or j.ats else "")
        + (f" → ~{e(ai.get('ats_score_estimate'))}% after tailoring" if ai and ai.get("ats_score_estimate") else ""),
    ]
    if j.check:
        visa = {"none": "no visa needed", "offered": "visa sponsorship offered", "needed": "visa needed",
                "blocked": "no sponsorship"}.get(j.check.get("visa", ""), "")
        lines.append(f"🤖 Chance <b>{e(j.check.get('chance', 0))}%</b> — {e(j.check.get('why', ''))}"
                     + (f" · 🛂 {visa}" if visa else ""))
    if j.salary:
        lines.append(f"💰 {e(j.salary)}")
    if j.posted:
        lines.append(f"🗓 posted {j.posted:%d %b %Y}  ·  via {e(j.source)}")
    if j.matched:
        lines.append(f"✅ You have: {e(', '.join(j.matched[:10]))}")
    if j.missing:
        lines.append(f"❌ Missing: {e(', '.join(j.missing[:10]))}")
    if ai and ai.get("fit_summary"):
        lines.append(f"\n🧠 {e(ai['fit_summary'])}")
    tips = tailor._listify(ai.get("boost_tips")) if ai else tailor.basic_tips(j)
    if tips:
        lines.append("\n<b>Boost your application:</b>")
        lines += [f"• {e(t)}" for t in tips[:6]]
    return "\n".join(lines)


# ---------------------------------------------------------------- phases
def screen_new(matches: list[Job], cfg: dict) -> tuple[list[Job], list[Job]]:
    """AI-reads each new match against her real profile. Returns (kept, dropped); unscreened ones are kept
    (they are screened on a later run before being alerted)."""
    verdicts = screen.screen([dashboard.record(j, None) for j in matches[:cfg.get("screen_new_per_run", 200)]])
    for j in matches:
        j.check = verdicts.get(j.id)
    dropped = [j for j in matches if j.check is not None and not screen.passes(j.check)]
    kept = [j for j in matches if j.check is None or screen.passes(j.check)]
    kept = best_first(kept)
    print(f"AI screening: {len(verdicts)} checked, {len(dropped)} dropped as irrelevant or out of reach")
    return kept, dropped


DESC_KEYS = ("desc_from", "desc_checked", "desc_url", "employer_location")


def reuse_full_postings(jobs: list[Job], known: dict) -> None:
    """Postings already read on an earlier run: use that text from the start, not the source's one-line summary."""
    for j in jobs:
        old = known.get(j.id) or {}
        if old.get("desc_from") and describe.is_short({"kind": j.kind, "source": j.source, "description": j.description}):
            j.description = old["description"]
            for k in DESC_KEYS:
                setattr(j, k, old.get(k, ""))


def read_full_postings(matches: list[Job], cv_text: str, cfg: dict) -> tuple[list[Job], list[Job]]:
    """Reads the employer's full posting for matches that only had a title, then runs the rules and the AI check again
    on the real text. Returns (kept, dropped)."""
    rows = {j.id: {"id": j.id, "title": j.title, "url": j.url, "kind": j.kind, "source": j.source,
                   "description": j.description, "link_how": getattr(j, "link_how", "direct"),
                   "desc_from": getattr(j, "desc_from", "")} for j in matches}
    gained = {r["id"] for r in describe.fill(list(rows.values()))}
    closed = {k for k, r in rows.items() if r.get("closed")}
    read = [j for j in matches if j.id in gained]
    for j in read:
        j.description = rows[j.id]["description"]
        for k in DESC_KEYS:
            setattr(j, k, rows[j.id].get(k, ""))
    ok = score_jobs(read, cv_text, cfg)   # the real text can rule a job out (years, language, country)
    kept, dropped = screen_new(ok, cfg) if ok else ([], [])
    ids = {j.id for j in ok}
    dropped += [j for j in matches if j.id in closed or (j.id in gained and j.id not in ids)]
    print(f"Full postings: {len(gained)} read, {len(closed)} taken down, {len(dropped)} dropped after reading them")
    return best_first(kept + [j for j in matches if j.id not in gained and j.id not in closed]), dropped


def best_first(jobs: list[Job]) -> list[Job]:
    """Best priority first, without letting one company or one kind of work fill the top."""
    bal = dict(zip((id(j) for j in jobs), screen.balance(
        [(j.company, (j.check or {}).get("family", ""), rank(j.check)) for j in jobs]), strict=True))
    return sorted(jobs, key=lambda j: (bal[id(j)], j.score), reverse=True)


def send_alerts(top: list[Job], cv_text: str, cfg: dict, send: bool) -> tuple[dict, set[str]]:
    """Writes kits for the best ones and sends the cards. Returns (kits by id, ids delivered)."""
    if send and top:
        summary = "\n".join(f"{c}: {n}" for c, n in Counter(j.category for j in top).items())
        telegram.try_send_text(f"🔔 <b>{len(top)} new matches</b> — {datetime.now():%d %b %H:%M}\n{telegram.esc(summary)}")
    ai_limit = cfg.get("max_ai_tailoring_per_run", 5)
    tailored: dict = {}
    delivered: set[str] = set()
    for i, j in enumerate(top):
        ai = tailor.generate(j, cv_text, cfg) if i < ai_limit else None
        tailored[j.id] = ai
        card = format_card(j, ai)
        print("\n" + "-" * 60 + "\n" + card.replace("<b>", "").replace("</b>", "") + f"\n{j.url}")
        if not send:
            delivered.add(j.id)
            continue
        try:
            telegram.send_text(card, url=j.url)
            for f in tailor.write_docs(j, ai, OUT) if ai else []:
                telegram.send_file(f, caption=("✍️ Cover letter" if "Cover" in f.name else "📄 ATS CV tailored for this job")
                                   + f" — {j.title[:60]}")
            delivered.add(j.id)
        except Exception as ex:
            print(f"   telegram error: {ex}")  # not marked seen -> retried next run
    return tailored, delivered


def rank(check: dict | None) -> float:
    """Sort key: the agreed priority score (eligibility, EUR/USD, skills, hiring odds, career, schedule), or the
    skills chance for listings screened before it existed."""
    c = check or {}
    return c.get("priority", c.get("chance", 0) * 0.6)


def recategorize(listings: dict, cv_text: str, cfg: dict) -> int:
    """Runs every stored listing through today's rules again (categories, eligibility from Tunisia, exclusions), so
    the board always follows config.yaml. Removes the ones that no longer match; keeps AI verdicts and apply kits."""
    removed = 0
    for k, r in list(listings.items()):
        if str(r.get("source", "")).startswith("Curated"):
            continue
        posted = None
        try:
            posted = datetime.fromisoformat(r["posted"]) if r.get("posted") else None
        except ValueError:
            pass
        j = Job(id=k, title=r.get("title", ""), company=r.get("company", ""), url=r.get("url", ""),
                description=r.get("description", ""), location=r.get("location", ""), source=r.get("source", ""),
                kind=r.get("kind", "job"), work_mode=r.get("mode", "unknown"), posted=posted, salary=r.get("salary", ""))
        got = score_jobs([j], cv_text, {**cfg, "filters": {**cfg.get("filters", {}), "max_age_days": 3650}})
        if not got:
            del listings[k]
            removed += 1
        else:
            r.update(category=got[0].category, score=got[0].score, fit=got[0].fit)
    return removed


def backfill_screening(listings: dict, cfg: dict) -> None:
    """Screens older listings never checked, or checked with older rules (screen.VERSION); removes the ones that
    don't fit. A listing the AI could not judge this run keeps its old verdict."""
    pv = profile.current_version()
    todo = [r for r in listings.values() if "check" not in r or (
            screen.outdated(r["check"], pv) and not str(r.get("source", "")).startswith("Curated"))]
    todo.sort(key=lambda r: (r.get("check") or {}).get("v", 0) == screen.VERSION)   # old rules first
    todo = todo[:cfg.get("screen_backfill_per_run", 120)]
    if not todo:
        return
    verdicts = screen.screen(todo)
    gone = 0
    for k, v in verdicts.items():
        if screen.passes(v):
            listings[k]["check"] = v
        else:
            listings.pop(k, None)
            gone += 1
    print(f"AI screening of older listings: {len(verdicts)} checked, {gone} removed")


def lock_kits(listings: dict, cfg: dict) -> int:
    """Puts the real employers, titles and dates back into every saved CV (no AI needed). Returns how many changed."""
    bases, changed = resume.base_cvs({}), 0
    for r in listings.values():
        ai = r.get("ai") or {}
        if not isinstance(ai.get("ats_cv"), dict):
            continue
        if not isinstance(ai.get("student_ok"), bool):
            ai["student_ok"] = tailor.is_student(r.get("category", ""), cfg, r.get("kind", "job"), r.get("title", ""))
        fixed = resume.lock(ai["ats_cv"], bases, ai["student_ok"])
        if fixed != ai["ats_cv"]:
            ai["ats_cv"] = fixed
            changed += 1
    return changed


def backfill_kits(listings: dict, cv_text: str, cfg: dict) -> None:
    """Older good matches without an apply kit get one (best first; one kit per duplicate posting). Kits written before
    the full posting was read, from an older profile, or without a plan or a fact check are then rewritten."""
    limit = cfg.get("max_backfill_kits_per_run", 0)
    if not limit:
        return
    pv = profile.current_version()
    stale = lambda r: bool("ai" in r and pv and ((r["ai"] or {}).get("profile_v") != pv or not (r["ai"] or {}).get("plan")
                                              or not (r["ai"] or {}).get("fact_checked")))
    have = {dashboard._dupe_key(r) for r in listings.values() if "ai" in r and not stale(r)}
    todo = [r for r in listings.values() if ("ai" not in r or stale(r)) and r.get("check") and r.get("kind") != "event"]
    bal = dict(zip((r["id"] for r in todo), screen.balance(
        [(r.get("company", ""), r["check"].get("family", ""), rank(r["check"]) + (cfg.get("family_bonus") or {}).get(r["check"].get("family"), 0))
         for r in todo]), strict=True))
    todo.sort(key=lambda r: ("ai" not in r, bal[r["id"]], FIT_RANK.get(r.get("fit"), 0)), reverse=True)
    picked, keys = [], set(have)
    for r in todo:
        k = dashboard._dupe_key(r)
        if k not in keys:
            keys.add(k)
            picked.append(r)
        if len(picked) >= limit:
            break
    for r in picked:
        jb = Job(id=r["id"], title=r["title"], company=r.get("company", ""), url=r["url"],
                 description=r.get("description", ""), location=r.get("location", ""), kind=r.get("kind", "job"),
                 work_mode=r.get("mode", "remote"), category=r.get("category", ""),
                 matched=r.get("matched", []), missing=r.get("missing", []))
        ai = tailor.generate(jb, cv_text, cfg)
        if ai:
            listings[r["id"]] = {**r, "ai": dashboard.record(jb, ai)["ai"]}
            print(f"  kit backfilled: {r['title'][:60]}")


def prune(listings: dict, cfg: dict, today: str) -> int:
    """Removes listings past their deadline, taken down by the company, written in a language she doesn't speak,
    with an excluded title (e.g. front-office customer service), or unpaid internships."""
    f = cfg.get("filters", {})
    banned = f.get("exclude_required_languages", [])
    keep_unpaid = f.get("unpaid_internships", True)
    cats = {c["name"] for c in cfg.get("categories", [])}   # a category taken out of config.yaml takes its listings with it
    removed = 0
    for k in list(listings):
        r = listings[k]
        dl = enrich.apply(dict(r)).get("deadline") or ""
        board = "-".join(k.split("-")[:2])
        lang = written_in(f"{r.get('title', '')} {r.get('description', '')}")
        text = f"{r.get('title', '')} \n{r.get('description', '')}"
        unwanted = (not str(r.get("source", "")).startswith("Curated") and title_excluded(r.get("title", ""), cfg)) or (
            not keep_unpaid and r.get("kind") == "internship" and unpaid(text)) or (
            r.get("kind") in f.get("exclude_kinds", [])) or (
            cats and r.get("category") and r["category"] not in cats) or (
            f.get("tunisia_eligible_only") and not from_tunisia(r.get("kind", "job"), r.get("mode", ""), r.get("location", ""), text))
        if r.get("closed") or (dl and dl < today) or (board in sources.BOARDS_OK and k not in sources.LIVE_IDS) or (lang and lang in banned) or unwanted:
            del listings[k]
            removed += 1
    return removed


_GENDER = re.compile(r"\((?:[hfmwdx]\s*/\s*)+[hfmwdx]\)|\b(?:h/f|f/h|m/f/d|m/w/d|f/m/x)\b", re.I)


def role_stem(title: str) -> str:
    """'Alternance Développeur Web - Attichy (F/H) (Apprentissage)' -> 'alternance développeur web':
    the same role posted once per city / campus collapses to one key."""
    t = _GENDER.sub(" ", title.lower())
    t = re.split(r"\s+[-–—|]\s+|\s*\(", t)[0]
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


# words that say where or how a role is done, never what it is: "Support Engineer - Remote" is "Support Engineer"
_NOT_THE_ROLE = set(["remote", "hybrid", "onsite", "on", "site", "full", "part", "time", "contract", "freelance", "permanent", "temporary", "cdi", "cdd", "stage", "internship", "apprentissage", "alternance", "new", "urgent", "all", "genders", "worldwide", "anywhere", "emea", "europe", "americas", "apac", "global", "home", "office"])


def _words(s: str) -> set[str]:
    return set(re.sub(r"[^\w\s]", " ", _GENDER.sub(" ", (s or "").lower())).split())


def same_opening(a: dict, b: dict) -> bool:
    """Two listings with the same role stem are one opening only when nothing says they differ: the rest of the
    title is a place, work mode or contract, or both full postings say the same thing. "Support Engineer - Payments"
    and "Support Engineer - Identity" stay two jobs. When in doubt, both stay."""
    wa, wb = _words(a.get("title", "")), _words(b.get("title", ""))
    places = _words(a.get("location", "")) | _words(b.get("location", "")) | _NOT_THE_ROLE
    if (wa ^ wb) <= places:
        return True
    if describe.is_thin(a) or describe.is_thin(b):
        return False
    body = lambda r: " ".join((r.get("description") or "").replace(r.get("title", ""), " ").split())[:1500]
    return difflib.SequenceMatcher(None, body(a), body(b)).quick_ratio() >= 0.9 and \
        difflib.SequenceMatcher(None, body(a), body(b)).ratio() >= 0.9


def _also(r: dict) -> list[dict]:
    return [{"source": r.get("source", ""), "url": r.get("url", ""), "title": r.get("title", "")}] + list(r.get("also") or [])


# "ISCOD", "iSCOD" and "Iscod Alternance" are one school; "Acme Careers" is Acme
_COMPANY_NOISE = re.compile(r"\b(alternance|recrutement|careers?|jobs?|hiring|group|groupe|ltd|limited|inc|sas|sa|gmbh|srl|plc|llc)\b", re.I)


def thin(listings: dict, cfg: dict) -> int:
    """One listing per opening per company (copies merged into the best one, their links kept under "also"), and a cap
    per company and category (best chance first). Stops one school or agency (e.g. 20 near-identical alternance ads)
    from flooding the board, without merging different jobs that share a title start."""
    caps = cfg.get("max_per_company", {}) or {}
    default_cap = int(caps.get("default", 10)) if isinstance(caps, dict) else int(caps)
    cap_for = lambda cat: int(caps.get(cat, default_cap)) if isinstance(caps, dict) else default_cap
    rank = lambda r: ((r.get("check") or {}).get("chance", 0), r.get("score", 0), r.get("found", ""))
    groups: dict[str, list] = {}
    for k, r in listings.items():
        company = _COMPANY_NOISE.sub(" ", (r.get("company") or "").lower())
        company = " ".join(re.sub(r"[^\w\s]", " ", company).split())
        if not company or str(r.get("source", "")).startswith("Curated"):
            continue  # opportunity blogs leave the company empty; hand-picked programmes stay as they are
        groups.setdefault(f"{company}|{r.get('category', '')}", []).append(k)
    removed = 0
    for keys in groups.values():
        keys.sort(key=lambda k: rank(listings[k]), reverse=True)
        cap = cap_for(listings[keys[0]].get("category", ""))
        kept: list[str] = []
        for k in keys:
            r = listings[k]
            twin = next((x for x in kept if role_stem(listings[x].get("title", "")) == role_stem(r.get("title", ""))
                         and same_opening(listings[x], r)), None)
            if twin:
                seen = {a["url"] for a in listings[twin].get("also") or []} | {listings[twin].get("url")}
                listings[twin]["also"] = (list(listings[twin].get("also") or [])
                                          + [a for a in _also(r) if a["url"] not in seen])[:10]
            if twin or len(kept) >= cap:
                del listings[k]
                removed += 1
                continue
            kept.append(k)
    return removed


def run(dry: bool = False) -> int:
    load_env()
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    # living profile (cv/profile.yaml, kept encrypted in cv.enc): only confirmed facts reach the AI
    prof_text, ver = profile.for_ai()
    if prof_text:
        cfg["profile"] = prof_text
        print(f"Profile version {ver} loaded")
    cv_text = (resume.text() or load_cv(find_cv(ROOT / "cv")))
    print(f"CV loaded ({len(cv_text)} chars). AI writing: {'ON' if llm.available() else 'OFF (no free key set)'}")
    today = date.today().isoformat()

    with phase("fetch"):
        print("Fetching opportunities…", flush=True)
        jobs = fetch_all(cfg)
    seen = load_seen()
    fresh = new_jobs(jobs, seen)
    print(f"{len(jobs)} fetched, {len(fresh)} new")

    if dashboard.enabled():
        reuse_full_postings(fresh, dashboard.load())
    curated = [j for j in jobs if j.source.startswith("Curated") and not deadline_passed(j, today)]
    with phase("score"):
        matches = score_jobs([j for j in fresh if not j.source.startswith("Curated")], cv_text, cfg)
    with phase("screen"):
        matches, dropped = screen_new(matches, cfg)
    stamp = now_iso()
    if not dry:
        for j in dropped:  # never look at them again
            seen[j.id] = stamp
    matches = [j for j in curated if j.id not in seen] + matches
    with phase("links"):   # RemJobs hides apply links behind a paywall: link the employer's own page instead
        rj = [j for j in matches if "remjobs.works" in j.url]
        if rj and not dry:
            print(f"Direct employer links: {direct.resolve_jobs(rj)} of {len(rj)} new RemJobs jobs")
    if not dry:
        with phase("full postings"):
            matches, gone = read_full_postings(matches, cv_text, cfg)
            for j in gone:
                seen[j.id] = stamp
    limit = cfg.get("max_alerts_per_run", 8)
    top = [j for j in matches if j.check][:limit]  # only screened ones go to Telegram
    print(f"{len(matches)} match your profile; sending top {len(top)}")

    send = telegram.configured() and not dry
    if not dry and not telegram.configured():
        print("!! TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set — printing only.")
    with phase("alerts"):
        tailored, delivered = send_alerts(top, cv_text, cfg, send)
    if not dry:
        for j in top:
            if j.id in delivered:
                seen[j.id] = seen[dedupe_key(j)] = stamp

    if dashboard.enabled() and not dry:
        with phase("dashboard"):
            listings = dashboard.load()
            for j in curated + matches:  # every match goes on the website, even beyond the Telegram limit
                dashboard.upsert(listings, dashboard.record(j, tailored.get(j.id)))
            print(f"Direct employer links for older listings: {direct.resolve(list(listings.values()))} found")
            read = describe.fill(list(listings.values()))
            for r in read:   # judged and written from the title alone: screen again, and rewrite the kit in time
                if r.get("check"):
                    r["check"]["v"] = 0
                if r.get("ai"):
                    r["ai"]["profile_v"] = "before the full posting"
            print(f"Full postings for older listings: {len(read)} read")
            print(f"Re-checked the board against today's rules: {recategorize(listings, cv_text, cfg)} no longer fit")
            backfill_screening(listings, cfg)
            fixed = lock_kits(listings, cfg)
            if fixed:
                print(f"Saved CVs: exact employers, titles and dates restored in {fixed}")
            backfill_kits(listings, cv_text, cfg)
            print(f"Removed {prune(listings, cfg, today)} expired or closed listings, "
                  f"{thin(listings, cfg)} repeats (same role / too many from one company)")
            dashboard.save(listings)
            notify = (lambda text, link: telegram.try_send_text(text, url=link, button="📧 Open in Gmail")) if send else None
            responses = gmail.check(listings, notify)
            if send and reminders.send_morning_digest(responses, telegram.try_send_text, datetime.now(UTC)):
                print("Reminders: morning digest sent")
            print(f"Dashboard: {len(listings)} listings -> {dashboard.build(listings, cv_text, cfg, responses)}")
    elif not dashboard.enabled():
        print("Dashboard skipped: set DASHBOARD_PASSWORD to build the website.")

    if not dry:
        # Non-matches are remembered so they aren't re-scored forever. Matches not delivered yet (beyond this
        # run's limit, not screened yet, or a Telegram error) stay unseen and are retried next run.
        pending = {j.id for j in matches if j.id not in delivered}
        for j in fresh:
            if j.id not in pending:
                seen.setdefault(j.id, stamp)
        save_seen(seen)
        # read by the workflow's gate: the next scheduled run starts ~3 hours after this one
        (ROOT / "state" / "last_run.txt").write_text(now_iso(), encoding="utf-8")
    if send and not top and cfg.get("notify_when_empty", False):
        telegram.try_send_text("😴 No new matching opportunities this round.")
    return 0


def main() -> None:
    for stream in (sys.stdout, sys.stderr):  # emoji-safe output on Windows consoles
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--chat-id", action="store_true")
    ap.add_argument("--test-telegram", action="store_true")
    a = ap.parse_args()
    load_env()
    if a.chat_id:
        telegram.find_chat_id()
        return
    if a.test_telegram:
        telegram.send_text("✅ Job agent is connected! You'll get matches here.")
        print("sent")
        return
    code = run(dry=a.dry_run)
    sys.stdout.flush()
    sys.stderr.flush()
    # A download thread abandoned at its deadline must not keep the process (and the GitHub run) alive.
    os._exit(code)


if __name__ == "__main__":
    main()
