"""Writing engine (Flous v2, phase 4): which master CV and letter strategy an application gets, and the claim
checker that runs on every apply kit before it counts as "ready".

  * 3 master CVs: AI & Engineering, Fintech & Operations, Research & AI Safety. Each application gets a tailored
    version of ONE of them, never everything at once.
  * A letter strategy per kind of opportunity (job, fintech role, fellowship, master's, conference grant, programme).
  * Letter steps: real requirements and mission -> her 3 strongest TRUE stories from the achievement bank -> link
    each one specifically -> draft -> claim check -> no generic phrases.
  * The claim checker: every number, employer and name must come from her profile, CV or the posting; no
    placeholders; no studies on job applications; no unconfirmed facts; no "thrilled to apply" phrases.

The dashboard runs the same checks in the browser (the rules are sent in the payload by for_dashboard()).
"""
from __future__ import annotations

import re

from .tailor import AI_CATEGORIES, CV_AI, CV_OPS, STUDY_RE

CV_RESEARCH = ("RESEARCH & AI SAFETY CV. Headline in this spirit (adapt to the programme): 'Computer Science Graduate | "
               "Applied Machine Learning | LLM Reliability & AI Safety'. Lead with research-style work: the TAV Airports "
               "LSTM forecasting and the Enova Robotics predictive-maintenance work told as method -> data -> evaluation "
               "-> result, then her ML / LLM / RAG projects, certifications and academic record. The PayPal Europe "
               "operations work (through Transcom) is one short entry showing rigour and responsibility. Never claim "
               "publications, research positions, fellowships or awards that are not in the profile.")

MASTERS = {
    "ai": ("🤖 AI & Engineering", CV_AI),
    "ops": ("💳 Fintech & Operations", CV_OPS),
    "research": ("🔬 Research & AI Safety", CV_RESEARCH),
}

STRATEGIES = {
    "job": ("JOB APPLICATION (AI, data or software). Cover letter 250-350 words to the hiring team: open with the one "
            "thing she has done that is closest to the role's main task, then two more proofs tied to two named "
            "requirements, then what she would do in the first months. Plain, confident, specific."),
    "fintech": ("FINTECH / OPERATIONS JOB. Cover letter 250-350 words: open with her PayPal Europe operations work "
                "(through Transcom) and the kind of cases she resolves, tie it to the role's main duties (disputes, KYC, "
                "escalations, quality metrics, tooling), then her SQL / Python / AI skills as an extra edge. Never say "
                "she was employed by PayPal directly."),
    "fellowship": ("FELLOWSHIP / PROGRAMME. Personal statement 400-500 words: the problem she wants to work on and "
                   "why, what she has already built or studied that prepares her (2-3 true stories), what she will "
                   "do during the fellowship, and what she will do with it afterwards (including in Tunisia)."),
    "masters": ("MASTER'S SCHOLARSHIP. Statement of purpose 500-700 words: academic background and record, the "
                "projects and work that led her to this field, why THIS programme (name specific courses, labs or "
                "strengths from the page only if the page states them), career plan after the degree, and how the "
                "scholarship's goals fit hers. No flattery of the university."),
    "conference": ("CONFERENCE / TRAVEL GRANT. Motivation 200-300 words: why this event for her work now, what she "
                   "will learn and contribute (a project, questions, sharing it with Tunisian students afterwards), and "
                   "why the grant matters. Short and concrete."),
    "mobility": ("MOBILITY / WORK-ABROAD PROGRAMME. Motivation 300-400 words: why this country and programme, the "
                 "skills she brings (professional experience first), how she will adapt (languages, past work with "
                 "European clients), and her plan during and after the stay."),
}

WRITING_STEPS = ("HOW TO WRITE THE LETTER AND ANSWERS: 1) find the posting's 3 most important real requirements and, "
                 "if the page states it, the organisation's mission; 2) pick the 3 stories from the ACHIEVEMENT BANK in "
                 "the profile that best prove them (list their ids in \"stories_used\"); 3) link each story to one "
                 "requirement with a concrete detail (what she did, with what, the result exactly as written); "
                 "4) every number, employer, date, tool and award must come from the profile or CV: if it is not "
                 "there, leave it out; 5) never use these phrases or anything like them: {banned}.")

BANNED = ["thrilled to apply", "excited to apply", "i am writing to express my interest", "perfect fit", "ideal candidate",
          "esteemed organization", "esteemed organisation", "dynamic team", "fast-paced environment", "passionate about",
          "leverage my skills", "hit the ground running", "team player", "go-getter", "think outside the box",
          "i believe i would be a great", "unique opportunity", "i am confident that i", "valuable asset",
          "proven track record", "rockstar", "synergy", "world-class", "cutting-edge"]

PLACEHOLDER = re.compile(r"\[[^\]\n]{2,40}\]|\{[a-z_ ]{2,30}\}|\bX{2,}\b|lorem ipsum|\byour name\b|\bcompany name\b|"
                         r"hiring manager'?s? name|\binsert\b", re.I)
NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*%?")
RESEARCH_RX = re.compile(r"\b(research|safety|alignment|fellow(ship)?|phd|lab|scholar|summer school)\b", re.I)
AI_RX = re.compile(r"\b(ai|ml|machine learning|data|software|engineer(ing)?|developer|python|llm|nlp|computer vision)\b", re.I)
OPS_RX = re.compile(r"\b(fintech|payments?|kyc|aml|disputes?|operations|support|customer|onboarding|compliance|risk)\b", re.I)


def master_for(category: str, typ: str, title: str) -> str:
    """Which of the 3 master CVs this application starts from."""
    if typ in ("fellowship", "scholarship", "conference") or (typ != "job" and RESEARCH_RX.search(title)):
        return "research"
    if OPS_RX.search(title) and not re.search(r"\b(ml|ai|machine learning|data scientist|engineer)\b", title, re.I):
        return "ops"
    if str(category).startswith(AI_CATEGORIES) or AI_RX.search(title):
        return "ai"
    return "ops"


def strategy_for(typ: str, master: str, title: str = "") -> str:
    if typ == "scholarship":
        return "masters" if re.search(r"master|msc|m\.sc|degree|graduate", title, re.I) or not title else "fellowship"
    if typ in ("fellowship", "conference", "mobility"):
        return typ
    return "fintech" if master == "ops" else "job"


def prompt_parts(category: str, typ: str, title: str) -> dict:
    """What tailor.PROMPT's {cv_version}, {kind_note} and {writing_steps} are filled with."""
    m = master_for(category, typ, title)
    return {"master": m, "cv_version": MASTERS[m][1], "kind_note": "LETTER STRATEGY: " + STRATEGIES[strategy_for(typ, m, title)],
            "writing_steps": WRITING_STEPS.format(banned="; ".join(f'"{b}"' for b in BANNED))}


# ---------------------------------------------------------------- claim checker
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w%.,]+", " ", str(s).lower())).strip()


def _num(n: str) -> str:
    return n.rstrip(".,").replace(",", "")


def texts(ai: dict) -> dict[str, str]:
    """Every piece of text she would send, by where it appears."""
    out = {}
    for k, label in (("cover_letter", "Cover letter"), ("tailored_summary", "Summary"), ("tailored_headline", "Headline")):
        if isinstance(ai.get(k), str):
            out[label] = ai[k]
    for i, a in enumerate(ai.get("screening_answers") or []):
        if isinstance(a, dict):
            out[f"Answer {i + 1}"] = str(a.get("answer", ""))
    cv = ai.get("ats_cv") if isinstance(ai.get("ats_cv"), dict) else {}
    if cv:
        out["CV summary"] = str(cv.get("summary", "")) + " " + str(cv.get("headline", ""))
        for e in cv.get("experience") or []:
            if isinstance(e, dict):
                out[f"CV · {e.get('company', '')}"] = " ".join(map(str, e.get("bullets") or [])) + " " + str(e.get("dates", ""))
        for p in cv.get("projects") or []:
            if isinstance(p, dict):
                out[f"CV · {p.get('name', '')}"] = " ".join(map(str, p.get("bullets") or []))
    return out


def pending_terms(pending: list[dict], confirmed_text: str) -> dict[str, list[str]]:
    """What would show that a letter uses an unconfirmed fact: the words listed under `terms:` in profile.yaml, plus
    the fact's own numbers / codes and full names of 3+ words that the confirmed profile never uses. (Single common
    words like "Data Science" or "France" are never guessed: they appear in honest letters too.)"""
    known = _norm(confirmed_text)
    out = {}
    for p in pending or []:
        t = p.get("text", "")
        # decimals (15.36) and codes (CS-03); never plain numbers or years ("2026-27" is in honest letters too)
        words = re.findall(r"\b(?:\d+[.,]\d+|[A-Za-z]+-\d+|\d+[A-Za-z]+\d*)\b", t) + re.findall(r"\b[A-Z][\w-]+(?:\s+[A-Z][\w-]+){2,}\b", t)
        words = [w for w in words if len(w) >= 3] + [str(x) for x in p.get("terms") or []]
        terms = sorted({w for w in words if _norm(w) not in known})
        if terms:
            out[p.get("id", "")] = terms
    return out


def check(ai: dict | None, source: str, name: str = "", student_ok: bool = True,
          pending: dict[str, list[str]] | None = None) -> list[dict]:
    """Problems in an apply kit. level "error" = must be fixed before sending; "warn" = worth a look.
    `source` is everything she may truthfully say: profile + CV + the posting."""
    if not ai:
        return []
    issues = []
    src = _norm(source)
    nums = {_num(n) for n in NUMBER.findall(src)}
    def add(level, where, what, why):
        issues.append({"level": level, "where": where, "what": what, "why": why})

    for where, t in texts(ai).items():
        low = t.lower()
        invented = sorted(n for n in {_num(n) for n in NUMBER.findall(_norm(t))} - nums
                          if n and not re.fullmatch(r"20[2-3]\d", n) and n not in ("0", "1", "2"))
        found = ([("error", n, "number not in your profile, CV or the posting") for n in invented]
                 + [("error", m.group(0), "placeholder left in the text") for m in PLACEHOLDER.finditer(t)]
                 + [("warn", b, "generic phrase: say something specific instead") for b in BANNED if b in low]
                 # case matters for unconfirmed facts: "Wave" the name, not "a wave"
                 + [("error", term, f"unconfirmed fact ({pid}): confirm it on the Profile page first")
                    for pid, terms in (pending or {}).items() for term in terms if re.search(r"\b" + re.escape(term) + r"\b", t)])
        if not student_ok and STUDY_RE.search(t):
            found.append(("error", STUDY_RE.search(t).group(0), "job application: don't mention studies in progress"))
        for level, what, why in found:
            add(level, where, what, why)
    cv = ai.get("ats_cv") if isinstance(ai.get("ats_cv"), dict) else {}
    for e in cv.get("experience") or []:
        company = str((e or {}).get("company", "")).split("(")[0].strip() if isinstance(e, dict) else ""
        if company and _norm(company) not in src and _norm(company.split()[0]) not in src.split():
            issues.append({"level": "error", "where": "CV", "what": company, "why": "employer not in your profile or CV"})
    if name:
        if cv and _norm(cv.get("name", "")) != _norm(name):
            issues.append({"level": "error", "where": "CV", "what": str(cv.get("name", "")), "why": f"name should be {name}"})
        if isinstance(ai.get("cover_letter"), str) and ai["cover_letter"].strip() and name.split()[0].lower() not in ai["cover_letter"].lower():
            issues.append({"level": "warn", "where": "Cover letter", "what": "signature", "why": f"not signed {name}"})
    seen, out = set(), []
    for i in issues:
        k = (i["where"], i["what"].lower(), i["why"])
        if k not in seen:
            seen.add(k)
            out.append(i)
    return out


def errors(issues: list[dict]) -> int:
    return sum(i["level"] == "error" for i in issues)


def feedback(issues: list[dict]) -> str:
    """The retry instruction: exactly what to fix."""
    lines = [f"- {i['where']}: \"{i['what']}\" ({i['why']})" for i in issues[:20]]
    return ("\n\nYOUR PREVIOUS ANSWER FAILED THE CLAIM CHECK. Return the full JSON again with these fixed "
            "(remove anything not supported by the profile or CV, never replace it with something else invented):\n"
            + "\n".join(lines))


def for_dashboard(pending: list[dict], confirmed_text: str) -> dict:
    """The same rules for the browser (the dashboard writes most kits)."""
    return {"masters": {k: {"label": v[0], "text": v[1]} for k, v in MASTERS.items()},
            "strategies": STRATEGIES, "steps": prompt_parts("", "job", "")["writing_steps"], "banned": BANNED,
            "placeholder": PLACEHOLDER.pattern, "study": STUDY_RE.pattern,
            "pending_terms": pending_terms(pending, confirmed_text)}


def stamp(ai: dict, issues: list[dict], master: str) -> dict:
    ai["checks"] = issues
    ai["master"] = master
    ai["ready"] = errors(issues) == 0
    return ai
