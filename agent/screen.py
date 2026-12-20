"""AI screening: reads each opportunity against Dorra's real profile and keeps only the ones that fit her targets
and that she can realistically get. Each listing gets a chance score (0-100) and a one-line reason.

Runs on the free Gemini tier in batches of 20, using the lighter model first, and remembers its verdicts
(stored on the listing), so each posting is screened once per rules version and profile version. Her profile comes from
cv/profile.yaml (confirmed facts only), never from a copy kept here.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from . import describe, enrich, llm, profile

TARGETS = """GOAL: international income in EUR or USD as fast as possible, from a job that also moves her toward AI
and fintech (fraud analytics, AI operations, applied ML). Paid, junior/entry-friendly. She searches THE WHOLE WORLD.

SITUATION: she lives in Sousse, Tunisia. First choice: REMOTE work for foreign employers she can do from Tunisia.
She will also move abroad for a good job or internship in any country, so on-site and hybrid roles abroad are welcome
(best when they offer visa sponsorship or relocation help). Pay: $300-500/month is an acceptable start (part-time),
$600-900 good, $1,000-1,200 full-time target.

HARD RULES (reject if broken):
- Reject Tunisian employers, Tunisian payroll and TND salaries. A foreign company posting "Remote - Tunisia" is FINE.
- Reject REMOTE jobs limited to residents of other countries (US-only, UK-only, EU residents only, "must already have
  the right to work in ..."): she cannot take those from Tunisia. On-site or hybrid jobs abroad are NOT rejected for
  their location.
- Reject unpaid, commission-only, events / hackathons / meetups / webinars / volunteer or ambassador calls.
- Reject senior / lead / manager / 3+ years required, and PhD-only roles.
- Reject sales, cold calling, telesales, appointment setting, debt collection, generic data entry, generic virtual
  assistant, and scripted call-centre work with no technical or operational progression.
- Reject postings that need a language she does not speak.

WHAT TO KEEP (best first):
A. Fintech, payments & financial ops (VERY HIGH): payments operations, transaction monitoring, disputes / chargebacks,
   payment investigations, fraud operations / prevention, risk ops, KYC / KYB / AML operations (entry-level only),
   trust & safety, merchant operations / support, reconciliation, account verification / security.
B. Technical & product support (VERY HIGH): technical support specialist / engineer, product support, application
   support, SaaS / API / integration / platform support, L1 / L2 support, implementation specialist, product
   operations, AI product operations, incident / support operations.
C. Customer success & international client operations (HIGH): customer success, onboarding, client operations,
   escalations, customer operations - at fintech, B2B SaaS, AI, developer-tools, cloud or financial-software companies.
D. AI, LLM & generative AI (VERY HIGH): AI operations, AI evaluator / LLM evaluator, AI quality, AI trainer, AI data
   specialist, prompt evaluator, AI safety / responsible AI analyst, AI automation / implementation, conversation
   designer, RAG / LLM application developer (junior).
E. Data & analytics (HIGH): junior data analyst, data operations, fraud / risk / payments / product data analyst, BI,
   reporting, SQL analyst, data quality, junior data scientist.
F. Software engineering (MEDIUM-HIGH): junior / graduate Python, backend, FastAPI, full-stack, Node, React, integration,
   data engineer, ML / AI / NLP / LLM engineer - graduate or associate level only.
G. QA & testing (HIGH): QA analyst, manual / API tester, UAT, AI / LLM quality evaluator, bug triage.
H. Business & technical operations (MEDIUM-HIGH): business / revenue / platform / marketplace / partner operations,
   process improvement, workflow, technical documentation, service delivery - international, with progression.
I. AI training, freelance & expert contracts (VERY HIGH for fast income): LLM / AI evaluation, French / Arabic /
   English AI evaluation, annotation, coding evaluation, Python code review, search relevance, localization.
J. Paid research assistant roles in AI / data / CS (MEDIUM).
- Scholarships / fellowships with a stipend open to Tunisians (separate, lower priority than jobs)."""

PROMPT = """You screen job postings for one person. Be strict and honest: she keeps getting irrelevant results.
Never invent salary, currency or location eligibility: say "unverified" when the posting does not state it.

HER CONFIRMED PROFILE (the only facts about her you may use):
{profile}

{targets}

HOW TO READ A POSTING: "listing label" is what a job website says about the location and can be wrong. "employer's page"
and the text are the employer's own words and always win: if they name only other countries (e.g. "US", "France Remote;
Germany Remote", "must be based in ..."), geo is "rejected" even when the label says Worldwide. A posting marked TITLE ONLY
has no description: judge the title, use "unverified" for anything not stated, and do not give a chance above 70.

For EACH posting below return:
- "keep": true only if it breaks no hard rule, fits one of A-J, and she has a realistic chance.
- "chance": 0-100, how well her skills and experience match (ignore location here).
- "hire": 0-100, how likely she is to be HIRED SOON (seniority fit, how many applicants, junior-friendliness).
- "career": 0-100, long-term value for a career in AI / fintech (scripted support = low, fraud ops / AI ops = high).
- "geo": "tunisia" (names Tunisia), "worldwide" (explicitly anywhere, no residence restriction), "region" (Africa,
  MENA, EMEA or another region that includes Tunisia), "relocation" (on-site or hybrid abroad AND the text offers visa
  sponsorship or relocation help, so she could move there), "abroad" (on-site or hybrid abroad, visa not mentioned),
  "unverified" (remote but eligibility not stated), or "rejected" (remote but restricted to other countries, or the
  text says no visa sponsorship / candidates must already have the right to work there).
- "currency": "EUR", "USD", "other" (e.g. GBP), "TND" or "unverified".
- "salary": the pay exactly as published (e.g. "$25/hr", "EUR 25,000/year"), or "" if not stated.
- "schedule": "flexible", "standard" (normal office hours), "shifts" (rotating / weekend shifts), "night", or "unknown".
- "employer": "foreign", "tunisian" or "unknown".
- "family": one of fintech_ops, tech_support, customer_success, ai, data, software, qa, business_ops, ai_training,
  research, scholarship, other.
- "why": max 14 words: why she qualifies, or what blocks her.

Postings:
{items}

Return ONLY JSON: {{"results": [{{"id": "<id>", "keep": true, "chance": 70, "hire": 60, "career": 80, "geo": "worldwide",
"currency": "USD", "salary": "", "schedule": "flexible", "employer": "foreign", "family": "fintech_ops", "why": "..."}}]}}"""

LITE = ["gemini-3.5-flash-lite"]
VERSION = 5   # raise when TARGETS change: every listing is screened again with the new rules


# sentences that decide whether she can get the job at all...
HARD = re.compile(r"\b(\d+\+?\s*(-\s*\d+\s*)?(years?|yrs?)|based in|must (be|have|live|reside)|reside|residen|eligib|"
                  r"authori[sz]|right to work|visa|sponsor|worldwide|anywhere|countries|location|fluen|native|degree)", re.I)
# ...and the ones about what the job is like
SOFT = re.compile(r"\b(experience|require|need to|located|remote|time ?zone|overlap|english|french|arabic|german|spanish|"
                  r"shift|weekend|night|hours|part[- ]time|full[- ]time|contract|freelance|salary|compensation|usd|eur|"
                  r"junior|entry[- ]level|senior)", re.I)


def digest(desc: str, limit: int = 1800) -> str:
    """The whole posting in a short form, in its own words and order: the opening, then every sentence that can rule
    her out (years, place, languages, degree), then requirements, hours and pay. Short postings are kept complete."""
    flat = " ".join(desc.split())
    if len(flat) <= limit:
        return flat
    parts = [x[:260] for x in (" ".join(x.split()) for x in re.split(r"(?<=[.!?;])\s+|\n+", desc)) if x]
    wanted = set(enrich.requirements(desc))
    lead, n = set(), 0
    for i, x in enumerate(parts):
        if n >= 300:
            break
        lead.add(i)
        n += len(x)
    tier = lambda i: 0 if i in lead else 1 if HARD.search(parts[i]) else 2 if parts[i] in wanted or SOFT.search(parts[i]) else 9
    picked, size = [], 0
    for i in sorted(range(len(parts)), key=lambda i: (tier(i), i)):
        if tier(i) < 9 and size + len(parts[i]) + 1 <= limit:
            picked.append(i)
            size += len(parts[i]) + 1
    return " ".join(parts[i] for i in sorted(picked))


def _item(r: dict) -> str:
    desc = digest(r.get("description") or "")
    if describe.is_thin(r):
        desc = "TITLE ONLY (no description available). " + desc
    return (f'- id: {r["id"]}\n  type: {r.get("kind", "job")} | {r.get("title", "")} | {r.get("company") or "-"} | '
            f'listing label: {r.get("location") or "location not stated"} | {r.get("mode", "")}'
            f'{" | employer page: " + r["employer_location"] if r.get("employer_location") else ""}'
            f'{" | pay: " + r["salary"] if r.get("salary") else ""}\n  text: {desc}')


def screen(rows: list[dict], batch: int = 20) -> dict[str, dict]:
    """Returns {id: verdict} for the rows it could judge (unjudged rows are left out). A verdict has keep, chance,
    hire, career, geo, currency, salary, schedule, employer, family, why and the computed priority."""
    out: dict[str, dict] = {}
    if not llm.available():
        return out
    about, pv = profile.for_screening(), profile.version(profile.load())
    if not about:
        print("  screening skipped: no profile (cv/profile.yaml) to compare the jobs with")
        return out
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        prompt = PROMPT.format(profile=about, targets=TARGETS, items="\n".join(_item(r) for r in part))
        try:
            ans = llm.ask_json(prompt, models=LITE, temperature=0.2)
            res = ans if isinstance(ans, list) else ans.get("results", [])
        except Exception as ex:
            print(f"  screening batch failed: {ex}")
            continue
        ids = {r["id"] for r in part}
        for x in res:
            if isinstance(x, dict) and x.get("id") in ids:
                try:
                    chance = max(0, min(100, int(x.get("chance", 0))))
                except (TypeError, ValueError):
                    chance = 0
                def num(key, x=x):
                    try:
                        return max(0, min(100, int(x.get(key, 0))))
                    except (TypeError, ValueError):
                        return 0
                v = {"keep": bool(x.get("keep")), "chance": chance, "hire": num("hire"), "career": num("career"),
                     "geo": str(x.get("geo", "unverified"))[:12].lower(), "currency": str(x.get("currency", "unverified"))[:12],
                     "salary": str(x.get("salary", "") or "")[:60], "schedule": str(x.get("schedule", "unknown"))[:10].lower(),
                     "employer": str(x.get("employer", "unknown"))[:10].lower(),
                     "family": str(x.get("family", "other"))[:24], "why": str(x.get("why", ""))[:140], "v": VERSION, "pv": pv}
                v["priority"] = priority(v)
                out[x["id"]] = v
    return out


GEO_PTS = {"tunisia": 25, "worldwide": 25, "region": 22, "relocation": 20, "unverified": 10, "abroad": 8}
CURRENCY_PTS = {"EUR": 20, "USD": 20, "unverified": 10, "other": 6}
SCHEDULE_PTS = {"flexible": 10, "standard": 8, "unknown": 6, "shifts": 3, "night": 0}


def priority(v: dict, fresh: bool = True) -> int:
    """Ranking out of 100, as agreed with Dorra (and her ChatGPT): eligibility from Tunisia 25, EUR/USD pay 20,
    skills 20, seniority / hiring odds 10, career value 10, schedule 10, freshness 5. Hard rules are in passes()."""
    cur = str(v.get("currency", "unverified"))
    return round(GEO_PTS.get(v.get("geo"), 10) + CURRENCY_PTS.get(cur.upper() if cur.upper() in ("EUR", "USD") else cur.lower(), 6)
                 + 0.20 * v.get("chance", 0) + 0.10 * v.get("hire", v.get("chance", 0))
                 + 0.10 * v.get("career", 50) + SCHEDULE_PTS.get(v.get("schedule"), 6) + (5 if fresh else 2))


def outdated(check: dict | None, pv: str = "") -> bool:
    """Judged with older rules, an older profile (pv = today's version), or before its full description was read."""
    c = check or {}
    return c.get("v") != VERSION or bool(pv and c.get("pv") != pv)


def balance(scored: list[tuple[str, str, float]]) -> list[float]:
    """Keeps one company or one kind of work from filling the top of the list. Takes (company, family, score) for each
    row and returns a ranking score for each: going from best to worst, every further job from the same company costs
    8 points and from the same family 2, so the 3 best AI-training gigs stay on top but the 20th doesn't hide a good
    fintech job. Nothing is removed."""
    left = set(range(len(scored)))
    companies: Counter = Counter()
    families: Counter = Counter()
    out = [0.0] * len(scored)
    while left:
        eff = lambda i: scored[i][2] - 8 * companies[scored[i][0]] - 2 * families[scored[i][1]]
        i = max(left, key=lambda i: (eff(i), scored[i][2], -i))
        out[i] = round(eff(i), 1)
        left.remove(i)
        company, family, _ = scored[i]
        if company:
            companies[company] += 1
        if family:
            families[family] += 1
    return out


def passes(check: dict | None, min_chance: int = 40) -> bool:
    """Relevant, realistic on skills, and none of the hard rules broken (eligibility, TND / Tunisian employer)."""
    if not check or not check.get("keep") or check.get("chance", 0) < min_chance or check.get("visa") == "blocked":
        return False
    if check.get("v", 0) >= 3 and (check.get("geo") == "rejected" or str(check.get("currency", "")).upper() == "TND"
                                   or check.get("employer") == "tunisian"):
        return False
    return True


if __name__ == "__main__":  # quick manual test: python -m agent.screen
    from .main import load_env
    from . import dashboard
    load_env()
    rows = list(dashboard.load().values())[:20]
    print(json.dumps(screen(rows), indent=1, ensure_ascii=False)[:3000])
