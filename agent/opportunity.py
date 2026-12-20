"""One model for every opportunity, whatever its kind (Flous v2, phase 1).

Every listing (job, fellowship, scholarship, conference, mobility) gets the same fields, so it can be verified,
ranked, prepared and tracked the same way:

  type        job | fellowship | scholarship | conference | mobility
  elig        {"tunisia": "yes" | "relocation" | "no" | "unknown", "quote": <the sentence it is based on>, "source": <where from>}
  funding     {"tuition": "covered" | "partial" | "unknown", "travel": ..., ...}: never just "fully funded"
  fees        "" or the sentence asking her to pay (pay-to-apply is always rejected)
  verdict     "verified" | "check" | "rejected", with "verdict_why" (what is unclear, or why it was rejected)
  evidence    [{"field": ..., "quote": ..., "url": ...}]: the exact sentences every decision came from

UNKNOWN is never treated as YES. Everything here is recomputed from the listing on every run, so old listings
are upgraded without losing anything they already had.
"""
from __future__ import annotations

import re
from datetime import datetime

TYPES = {
    "job": "💼 Jobs",
    "fellowship": "🔬 Fellowships",
    "scholarship": "🎓 Scholarships",
    "conference": "🎤 Conferences",
    "mobility": "✈️ Mobility",
}

# One application status list for every type (the dashboard's older names stay valid).
STATUSES = ["discovered", "saved", "preparing", "ready", "submitted", "received", "assessment", "interview",
            "offer", "accepted", "rejected", "withdrawn", "expired"]
# dashboard status -> universal status
FROM_DASHBOARD = {"new": "discovered", "saved": "saved", "queued": "ready", "applied": "submitted",
                  "assessment": "assessment", "interview": "interview", "offer": "offer", "rejected": "rejected",
                  "skip": "withdrawn", "received": "received", "accepted": "accepted", "withdrawn": "withdrawn",
                  "expired": "expired", "preparing": "preparing"}

CONFERENCE = re.compile(r"\b(conference|summit|symposium|summer school|winter school|spring school|workshop|"
                        r"congress|forum|travel grants?|student volunteer|bootcamp|hackathon)\b", re.I)
SCHOLARSHIP = re.compile(r"\b(scholarships?|bourses?|master'?s|msc|m\.sc|mba|phd|doctoral|ph\.d|erasmus mundus|"
                         r"stipendium|tuition|degree programme|study (in|abroad)|admission)\b", re.I)
FELLOWSHIP = re.compile(r"\b(fellowships?|fellows|visiting (researcher|scholar|student)|research (programme|program|"
                        r"residency)|residency|mentorship programme|accelerator)\b", re.I)
MOBILITY = re.compile(r"\b(working holiday|work and travel|digital nomad|nomad visa|work abroad|au pair|"
                      r"youth mobility|seasonal work|work permit programme|volunteer abroad)\b", re.I)


def opp_type(r: dict) -> str:
    """The kind of opportunity. An explicit "type" (from Search or config.yaml) always wins."""
    if r.get("type") in TYPES:
        return r["type"]
    title = r.get("title", "")
    cat = r.get("category", "")
    if MOBILITY.search(title):
        return "mobility"
    if CONFERENCE.search(title):
        return "conference"
    if r.get("kind") == "event":
        return "conference"
    if "Study + work" in cat or (SCHOLARSHIP.search(title) and not re.search(r"\b(engineer|analyst|specialist)\b",
                                                                              title, re.I)):
        return "scholarship"
    if r.get("kind") == "fellowship" or FELLOWSHIP.search(title):
        return "fellowship"
    return "job"


# ---- evidence: the exact sentence behind every decision -------------------------------------------------------

def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [" ".join(p.split()) for p in parts if 12 <= len(p.strip()) <= 400]


def _find(text: str, rx: re.Pattern) -> str:
    for s in _sentences(text):
        if rx.search(s):
            return s[:300]
    return ""


# "Middle East and North Africa: Palestine, Syria": a region followed by its country list that leaves Tunisia out
COUNTRY_LIST = re.compile(r"(africa|mena|middle east|emea|developing countries|global south)[^:.]{0,40}:|"
                          r"\b(\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|several|selected|certain)"
                          r"\s+([\w-]+\s+){0,4}countries|(following|eligible|listed|partner)\s+countries|"
                          r"countries\s+(listed|below)|list\s+of\s+(eligible\s+)?countries", re.I)


def _find_open(text: str, rx: re.Pattern) -> str:
    for s in _sentences(text):
        if rx.search(s) and (re.search(r"\btunisia", s, re.I) or not COUNTRY_LIST.search(s)):
            return s[:300]
    return ""


# programmes, scholarships and conferences: only a clear statement about who may apply counts
TN_YES_PROGRAM = re.compile(r"\btunisia\b|\btunisians?\b|all nationalities|any nationality|all countries|open to "
                            r"(applicants|candidates|students|everyone) (from )?(all|any|around the world|worldwide)|"
                            r"\bafrican? (students|applicants|nationals|citizens|countries)|"
                            r"(from|in) the global south|\bmena\b|middle east (and|&) (north )?africa|"
                            r"international (students|applicants) (are )?(welcome|eligible)", re.I)
# remote jobs: a worldwide or region statement is enough
TN_YES = re.compile(TN_YES_PROGRAM.pattern + r"|worldwide|work from anywhere|anywhere in the world|\bafrica\b|\bemea\b",
                    re.I)
TN_NO = re.compile(r"(citizens|residents|nationals) (of|from) (the )?(us|u\.s\.|united states|eu|european union|uk|"
                   r"united kingdom|canada|eea)( only)?\b.*\b(only|must|eligible)|\bonly (open to )?(us|u\.s\.|eu|uk|"
                   r"eea|canadian|american|european) (citizens|residents|nationals)|must (be|reside|live) (located |based )?"
                   r"in the (us|u\.s\.|united states|uk|united kingdom|eu)|eligible to work in the (us|uk|eu) without", re.I)

# ---- jobs: whose words count ----
# These sites write their own location label, so "Worldwide" there is not the employer speaking. Their descriptions are
# the employer's text, except RemJobs', which is put together by us until the real posting has been read.
AGGREGATORS = re.compile(r"^(remjobs|alignerr|himalayas|arbeitnow|remotive|remoteok|jobicy|we work remotely|working nomads|adzuna|"
                         r"jooble|reed|keejob)", re.I)
_OPEN = r"(worldwide|world-wide|globally|from anywhere|anywhere in the world|any(where| country| location)|all countries|" \
        r"\bafrica\b(?! republic)|\bmena\b|\bemea\b|middle east)"
_HIRING = r"\b(remote(ly)?|hir(e|es|ing)|candidates?|applicants?|applications?|open to|based|located|location|work(ing)? from|" \
          r"team members?|contractors?|live|reside|role is)\b"
JOB_OPEN = re.compile(rf"\btunisians\b|{_HIRING}[^.]{{0,90}}\btunisia\b|\btunisia\b[^.]{{0,40}}\b(remote|based)|all nationalities|any nationality|work from anywhere|{_HIRING}[^.]{{0,90}}{_OPEN}|"
                      rf"{_OPEN}[^.]{{0,60}}{_HIRING}", re.I)
# "supporting customers worldwide", "a global leader with offices in Africa": about the company, not about applicants
NOT_APPLICANTS = re.compile(r"\b(customers?|clients?|users?|businesses|companies|brands?|merchants?|partners?|offices?|markets?|"
                            r"people|organi[sz]ations?|teams?|communities|enterprises|millions?)\b(\W+\w+){0,4}?\W+"
                            r"(worldwide|globally|(across|in|from)( the)? (africa|mena|emea|middle east|all countries|any country))", re.I)


def _open_job(text: str) -> str:
    for s in _sentences(text):
        if JOB_OPEN.search(s) and (re.search(r"\btunisia", s, re.I)   # a list that names Tunisia is fine
                                   or not (NOT_APPLICANTS.search(s) or COUNTRY_LIST.search(s))):
            return s[:300]
    return ""


FUNDING_ITEMS = {
    "tuition": r"tuition|course fees?|programme fees?|registration fees? (is |are )?(waived|covered)",
    "travel": r"travel|flights?|airfare|air tickets?|round[- ]trip|transportation",
    "accommodation": r"accommodation|lodging|housing|hotel",
    "meals": r"meals|food|per diem|board\b",
    "visa": r"visa (costs?|fees?)",
    "insurance": r"(health|medical|travel) insurance",
    "stipend": r"stipend|monthly allowance|living allowance|living (expenses|costs)|salary|honorarium|grant of",
}
COVERED = r"(covered|covers|cover|paid|pays|provided|provides|includes?|included|reimburs\w*|waived|funded|free|offers?|" \
          r"receive|support|grant|allowance|including|incl)"
PARTIAL = re.compile(r"partial(ly)?|up to|contribution|discount|reduced|subsidi[sz]ed", re.I)
FEES = re.compile(r"(application|registration|processing|participation|admin(istration)?|program(me)?) fee\b(?! (is |are )?(waived|free|covered))|"
                  r"fee of \W?\d|\bpay (a|an|the) .{0,20}fee|non-refundable", re.I)
NO_FEE = re.compile(r"no (application |registration )?fees?|free (of charge|to apply)|fee (is |will be )?waived", re.I)


def funding(text: str, typ: str) -> dict[str, dict]:
    """What is paid for, item by item, each with the sentence that says so. Jobs only report the pay."""
    out: dict[str, dict] = {}
    items = ["stipend"] if typ == "job" else list(FUNDING_ITEMS)
    for item in items:
        rx = re.compile(rf"({FUNDING_ITEMS[item]}).{{0,140}}\b{COVERED}\b|\b{COVERED}\b.{{0,140}}({FUNDING_ITEMS[item]})", re.I)
        quote = _find(text, rx)
        if quote:
            out[item] = {"status": "partial" if PARTIAL.search(quote) else "covered", "quote": quote}
        else:
            out[item] = {"status": "unknown", "quote": ""}
    if typ != "job" and re.search(r"fully[- ]funded|all[- ]expenses?[- ]paid", text, re.I):
        q = _find(text, re.compile(r"fully[- ]funded|all[- ]expenses?[- ]paid", re.I))
        for item in ("travel", "accommodation"):   # "fully funded" alone is noted, but the rest stays unknown
            if out[item]["status"] == "unknown":
                out[item] = {"status": "claimed", "quote": q}
    return out


def eligibility(r: dict, text: str) -> dict:
    """Can someone living in Tunisia apply? Backed by the posting's own sentence, else by the AI check."""
    quote_no = _find(text, TN_NO)
    if quote_no and not re.search(r"\btunisia", quote_no, re.I):
        return {"tunisia": "no", "quote": quote_no, "source": "posting"}
    job = opp_type(r) == "job"
    chk = r.get("check") or {}
    geo = chk.get("geo")
    if job and r.get("relocation"):
        return {"tunisia": "relocation", "quote": r["relocation"], "source": "posting"}
    if job:
        source, label = str(r.get("source", "")), str(r.get("location", ""))
        own_text = bool(r.get("desc_from")) or not source.startswith("RemJobs")
        ai_no = geo == "rejected" and chk.get("v", 0) >= 4   # it read the full posting
        quote = _open_job(f"{r.get('title', '')}.\n{r.get('description', '')}") if own_text and not ai_no else ""
        if quote:
            return {"tunisia": "yes", "quote": quote, "source": "posting"}
        theirs = str(r.get("employer_location", "")) or ("" if AGGREGATORS.search(source) else label)
        if theirs and not ai_no and TN_YES.search(theirs):
            return {"tunisia": "yes", "quote": f"Location: {theirs}", "source": "employer's job page"}
        if theirs and r.get("employer_location") and geo != "rejected" and not re.fullmatch(r"\W*(fully )?remote\W*", theirs, re.I):
            return {"tunisia": "unknown", "quote": f"The employer's page says: {theirs}", "source": "employer's job page"}
        if label and geo != "rejected" and AGGREGATORS.search(source) and TN_YES.search(label):
            return {"tunisia": "unknown", "quote": f"{source} lists it as \"{label}\", but the employer's own page was not "
                    "seen saying so", "source": "job site label"}
    else:
        quote = _find_open(text, TN_YES_PROGRAM)
        if quote:
            return {"tunisia": "yes", "quote": quote, "source": "posting"}
    if not job:   # a programme abroad is on-site by design: its location says nothing about who may apply
        return {"tunisia": "unknown", "quote": f"AI check: {chk['why']}" if chk.get("why") else "",
                "source": "AI check" if chk.get("why") else ""}
    if geo == "rejected":
        return {"tunisia": "no", "quote": chk.get("why", ""), "source": "AI check"}
    if geo in ("tunisia", "worldwide", "region"):
        # the AI read it as open, but there is no sentence to show: still needs a look
        return {"tunisia": "unknown", "quote": f"AI check: {geo}. {chk.get('why', '')}".strip(), "source": "AI check"}
    if r.get("tunisia") == "no" and r.get("mode") == "remote":   # on-site abroad is not a "no" by itself
        return {"tunisia": "no", "quote": r.get("location", ""), "source": "location"}
    return {"tunisia": "unknown", "quote": "", "source": ""}


AI_FAMILIES = {"ai", "data", "research", "software", "ai_training"}
AI_TITLE = re.compile(r"\b(ai|ml|machine learning|deep learning|data|llm|nlp|computer vision|software|developer|python|"
                      r"engineer(ing)?|research|annotat\w*|evaluator)\b", re.I)


def group(r: dict) -> str:
    """The one shelf a listing sits on: "ai" (AI, ML, data, software, research, AI training), "other" (fintech, support,
    operations, QA...), "intern" (internships), "reloc" (jobs abroad with visa sponsorship / relocation help) or
    "programs" (fellowships, scholarships, conferences, mobility)."""
    if opp_type(r) != "job":
        return "programs"
    if r.get("kind") == "internship":
        return "intern"
    if r.get("relocation"):
        return "reloc"
    fam = (r.get("check") or {}).get("family")
    if fam:
        return "ai" if fam in AI_FAMILIES else "other"
    return "ai" if AI_TITLE.search(r.get("title", "")) else "other"


def apply(r: dict, today: str = "") -> dict:
    """Adds the universal fields to a dashboard record (after enrich.apply). Safe to run again and again."""
    text = f"{r.get('title', '')}.\n{r.get('location', '')}.\n{r.get('salary', '')}.\n{r.get('description', '')}"
    typ = r["type"] = opp_type(r)
    url = r.get("url", "")
    el = r["elig"] = eligibility(r, text)
    fund = r["funding"] = funding(text, typ)
    fee = "" if NO_FEE.search(text) else _find(text, FEES)
    # Search results: the AI read the page and its quotes were checked against the page text (search.record).
    # They fill in what the rules above could not tell; a sentence found by the rules is kept first.
    ai_el = r.get("ai_elig")
    if ai_el and el["tunisia"] == "unknown":
        el = r["elig"] = dict(ai_el)
    for k, v in (r.get("ai_funding") or {}).items():
        if k in fund and fund[k]["status"] in ("unknown", "claimed"):
            fund[k] = dict(v)
    fee = fee or r.get("ai_fee", "")
    r["fees"] = fee
    ev = [{"field": "eligibility", "quote": el["quote"], "url": url if el["source"] == "posting" else ""}] if el["quote"] else []
    ev += [{"field": k, "quote": v["quote"], "url": url} for k, v in fund.items() if v["quote"]]
    if fee:
        ev.append({"field": "fees", "quote": fee, "url": url})
    r["evidence"] = ev

    why: list[str] = []
    if el["tunisia"] == "no":
        verdict, why = "rejected", [f"Not open to Tunisia: {el['quote'][:140]}"]
    elif fee:
        verdict, why = "rejected", [f"Asks you to pay: {fee[:140]}"]
    elif today and r.get("deadline") and r["deadline"] < today:
        verdict, why = "rejected", [f"Deadline passed ({r['deadline']})"]
    else:
        if el["tunisia"] not in ("yes", "relocation"):
            why.append("Tunisia eligibility not stated on the page")
        if typ != "job":
            unclear = [k for k in CORE[typ] if fund[k]["status"] in ("unknown", "claimed")]
            if unclear:
                why.append("Funding unclear: " + ", ".join(unclear))
            unpaid = [k for k in CORE[typ] if fund[k]["status"] == "no"]
            if unpaid:
                why.append("Not paid for: " + ", ".join(unpaid))
            if not r.get("deadline"):
                why.append("No deadline found")
        verdict = "check" if why else "verified"
    r["verdict"], r["verdict_why"] = verdict, "; ".join(why)
    if typ != "job" or not (r.get("check") or {}).get("priority"):
        r["priority"] = 0 if verdict == "rejected" else priority(r, today)
    return r


# What must be paid for each type to count as funded (tuition only matters for studies).
CORE = {"job": ["stipend"], "scholarship": ["tuition", "travel", "accommodation", "stipend"],
        "fellowship": ["travel", "accommodation", "stipend"], "conference": ["travel", "accommodation"],
        "mobility": ["stipend", "travel"]}

# How much effort an application usually takes (hours), and how much it can change her situation.
EFFORT = {"job": 1, "conference": 2, "mobility": 4, "fellowship": 6, "scholarship": 10}
VALUE = {"job": 70, "conference": 55, "mobility": 60, "fellowship": 85, "scholarship": 90}


def priority(r: dict, today: str = "") -> int:
    """Out of 100 for fellowships, scholarships, conferences and mobility (jobs keep the AI check's priority):
    fit 35, what is actually paid 25, Tunisia eligibility 15, career / abroad value 15, urgency 10, minus effort."""
    typ = r.get("type", "job")
    fit = r.get("score") or 0
    fund = r.get("funding") or {}
    core = CORE.get(typ) or ["stipend"]
    paid = sum({"covered": 1, "partial": 0.5, "claimed": 0.3}.get((fund.get(k) or {}).get("status"), 0) for k in core) / len(core)
    elig = {"yes": 15, "relocation": 12, "unknown": 7, "no": 0}[(r.get("elig") or {}).get("tunisia", "unknown")]
    urgency = 0
    if today and r.get("deadline") and r["deadline"] >= today:
        left = (datetime.fromisoformat(r["deadline"]) - datetime.fromisoformat(today)).days
        urgency = 10 if left <= 21 else 6 if left <= 60 else 3
    pts = 0.35 * fit + 25 * paid + elig + 0.15 * VALUE.get(typ, 60) + urgency - EFFORT.get(typ, 3) * 0.5
    return max(0, min(100, round(pts)))


def status(dashboard_status: str) -> str:
    """The universal status for a dashboard status (used by trackers and reports)."""
    return FROM_DASHBOARD.get(dashboard_status or "new", "discovered")
