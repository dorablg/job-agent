"""AI screening: reads each opportunity against Dorra's real profile and keeps only the ones that fit her targets
and that she can realistically get. Each listing gets a chance score (0-100) and a one-line reason.

Runs on the free Gemini tier in batches of 20, using the lighter model first, and remembers its verdicts
(stored on the listing), so each posting is screened only once.
"""
from __future__ import annotations

import json

from . import llm

PROFILE = """Dorra Bouallegue, Sousse, Tunisia (Tunisian citizen: needs a visa for on-site work in the EU, UK or Gulf;
remote work from Tunisia is fine).
- BSc Computer Science (2025). Currently studying for an engineering degree (Diplôme d'ingénieur) at École Polytechnique de Sousse.
- ~1 year at PayPal Europe (via Transcom): customer service representative + team mentor (3 teams). Disputes, account
  limitations, transaction investigations, root-cause analysis, escalations, KPIs, ticket/case handling.
- AI & Predictive Maintenance intern (Enova Robotics, 2025): Python, ROS, SVM / Random Forest, data pipelines.
- AI intern, time-series forecasting with LSTM (TAV Airports, 2024): TensorFlow, EDA.
- Agile team lead (17 people, MERN + WebRTC project); web dev internships (MERN, PHP/MySQL).
- Skills: Python, SQL, JavaScript, FastAPI, Flask, React, Node.js, PostgreSQL, MongoDB, Docker, Git, AWS basics, Linux,
  machine learning, deep learning, LLMs, RAG, prompt engineering. Certifications: NVIDIA (DL, predictive maintenance),
  Google Gen AI, Oracle Cloud AI Associate, Cisco cybersecurity intro.
- Languages: Arabic (native), French (advanced), English (C1). No German, Italian, Dutch, Spanish, etc."""

TARGETS = """PRIORITY RIGHT NOW: she needs a PAID job quickly: a remote job she can do from Tunisia, or a full-time /
part-time job in Tunisia. Rank paid, junior, start-soon work highest. Unpaid internships are rejected.

ELIGIBILITY (strict): she lives in Sousse, Tunisia. Keep ONLY (a) jobs in Tunisia (on-site, hybrid or remote),
(b) remote jobs open to Tunisia, Africa, MENA, EMEA or worldwide / contractors anywhere, or (c) jobs abroad that
clearly offer visa sponsorship or relocation. Reject remote jobs limited to other countries (US/UK/EU residents only,
"must live in ..."), and on-site jobs abroad with no sponsorship (including French alternance).

WHAT SHE WANTS (keep these):
- Machine learning / AI / data science / data analyst / Python / software roles at junior, graduate or intern level,
  including AI startups and AI in finance.
- Fintech & banking operations: payments operations, fraud, KYC/AML, disputes/chargebacks, risk/transaction monitoring.
- Technical support and operations: application/production support, technical support engineer/analyst,
  implementation/integration support, service desk, QA/testing.
- CUSTOMER SUPPORT & BACK OFFICE, but only GOOD ones for her: she did a year of PayPal disputes/limitations/investigations
  and mentored 3 teams. Keep support, customer success, back-office, KYC, disputes, trust & safety roles at fintech,
  payments, banks, SaaS, AI, gaming, e-commerce or tech companies, especially French/Arabic/English bilingual ones
  and remote ones paid in EUR/USD. In Tunisia, keep them when the client or company is a fintech, bank, telecom or
  tech product (not cold-call telesales).
- Contract, freelance and part-time paid work that uses her skills: AI trainer / evaluator / red-teamer, data annotation
  & quality, prompt writing, Python / SQL / data / ML gigs, coding review, French/Arabic AI evaluation.
- Other roles she could realistically get with this background (junior solutions/customer-success engineer, junior
  business/product analyst in fintech or SaaS, trust & safety, tech/AI consulting graduate roles).
- Scholarships and fellowships with a stipend open to Tunisians (lower priority than jobs).

REJECT:
- Events of any kind: hackathons, conferences, meetups, workshops, GDG / Google Developer Group events, webinars,
  bootcamps, volunteer / ambassador / organizer calls.
- Sales, telesales, cold calling, appointment setting, debt collection, retail, receptionist / front desk, hospitality,
  healthcare support, and support jobs at companies unrelated to tech/finance (e.g. a furniture shop's call centre).
- Unpaid internships and unpaid "opportunities".
- Other fields (biology/chemistry/pharma lab science, marine, mechanical/electrical/networking hardware, ERP like SAP /
  PeopleSoft / Oracle EBS, legal, journalism, arts, medicine, public-sector policy, sales).
- Senior / lead / 3+ years required, PhD-required or academic staff posts.
- Postings written in or requiring a language she doesn't speak (German, Italian, Dutch, ...). French is FINE.
- Opportunities limited to nationalities she doesn't have.
- Paid courses, generic advice/listicle articles, expired programs."""

PROMPT = """You screen opportunities for one person. Be strict: she said she keeps getting irrelevant results.

{profile}

{targets}

For EACH opportunity below decide:
- "keep": true only if it matches what she wants, she is ELIGIBLE from Tunisia (see above) AND she has a realistic chance.
- "chance": 0-100, her realistic chance of being shortlisted / accepted on SKILLS AND EXPERIENCE alone
  (do not lower it for visas — that is reported separately).
- "visa": "none" (remote / no visa needed), "offered" (sponsorship or relocation mentioned), "needed" (on-site abroad,
  nothing said), or "blocked" (says no sponsorship / must already have the right to work there).
- "family": one of ml_ai, data, fintech_ops, back_office, tech_support, ticketing, research, consulting, analyst,
  customer_support, scholarship, part_time, other.
- "why": max 12 words, concrete (what fits or what blocks her).

Opportunities:
{items}

Return ONLY JSON: {{"results": [{{"id": "<id>", "keep": true, "chance": 70, "family": "ml_ai", "visa": "none", "why": "..."}}]}}"""

LITE = ["gemini-3.5-flash-lite"]
VERSION = 2   # raise when TARGETS change: every listing is screened again with the new rules


def _item(r: dict) -> str:
    desc = " ".join((r.get("description") or "").split())[:500]
    return (f'- id: {r["id"]}\n  type: {r.get("kind", "job")} | {r.get("title", "")} | {r.get("company") or "-"} | '
            f'{r.get("location") or "location not stated"} | {r.get("mode", "")}\n  text: {desc}')


def screen(rows: list[dict], batch: int = 20) -> dict[str, dict]:
    """Returns {id: {"keep", "chance", "family", "why"}} for the rows it could judge (unjudged rows are left out)."""
    out: dict[str, dict] = {}
    if not llm.available():
        return out
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        prompt = PROMPT.format(profile=PROFILE, targets=TARGETS, items="\n".join(_item(r) for r in part))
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
                out[x["id"]] = {"keep": bool(x.get("keep")), "chance": chance,
                                "family": str(x.get("family", "other"))[:24], "why": str(x.get("why", ""))[:120],
                                "visa": str(x.get("visa", ""))[:10], "v": VERSION}
    return out


def passes(check: dict | None, min_chance: int = 40) -> bool:
    """Relevant, realistic on skills, and not explicitly closed to people who need a visa."""
    return bool(check) and bool(check.get("keep")) and check.get("chance", 0) >= min_chance and check.get("visa") != "blocked"


if __name__ == "__main__":  # quick manual test: python -m agent.screen
    from .main import load_env
    from . import dashboard
    load_env()
    rows = list(dashboard.load().values())[:20]
    print(json.dumps(screen(rows), indent=1, ensure_ascii=False)[:3000])
