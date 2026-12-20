"""Tailored CV, cover letter and application tips for one opportunity."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from . import llm
from .sources import Job

PROMPT = """You are an expert career coach and ATS (applicant tracking system) specialist.
Candidate profile/preferences: {profile}

CANDIDATE CV:
\"\"\"{cv}\"\"\"

OPPORTUNITY (category: {category}; type: {kind}) — {title} at {company} ({location}, {mode})
\"\"\"{desc}\"\"\"

STUDENT RULE (very important): {student_rule}
{kind_note}
CV VERSION (very important): {cv_version}
{writing_steps}

Keywords from the posting already found in the CV: {matched}
Keywords from the posting missing from the CV: {missing}

STRICT RULES: never invent experience, degrees, employers, dates or numbers that are not in the CV.
Tools, software, platforms and technologies (e.g. Jira, Zendesk, Salesforce, Azure, ServiceNow, Excel) may appear
in the tailored CV ONLY if the CV above literally names them — otherwise they go in "skill_gaps", never in the CV.
Every sentence about her past must restate something the CV or profile really says. Never add a duty, outcome, scope or
working method because the posting asks for it (e.g. "standardised processes across teams", "resolved valid disputes" or "improved
accuracy" when the CV does not say so). One true bullet is better than two with an added claim.
You may rephrase, reorder and emphasise real CV content and use the posting's vocabulary for things
the candidate genuinely did. If a missing keyword is not supported by the CV, list it as a gap to learn,
do not add it to the CV.

Return ONLY a JSON object with these keys:
"plan": your plan, written FIRST, an object with keys
 "needs" (the 3-4 things this employer really needs, from the duties), "angle" (one sentence: how to present her for this role),
 "proof" (list of 2-4 objects with keys "need" and "evidence": the real experience that proves it),
 "leave_out" (list: real experiences or skills that do not help here), "letter_adds" (one sentence: what the letter says that
 the CV does not), "gaps" (list: requirements she does not meet, and the honest way to handle each),
"fit_summary": 2 sentences to the candidate, in the second person ("you have..."), on why this is (or is not) a good fit,
"stories_used": list of the achievement-bank ids the letter is built on (e.g. ["paypal-cases", "enova"]),
"ats_score_estimate": integer 0-100 for how well the CV would pass an ATS for this posting after your edits,
"keywords_to_add": list of missing keywords the candidate CAN truthfully add (with where to add them),
"skill_gaps": list of keywords/skills the candidate lacks,
"tailored_headline": one-line CV headline for this role,
"tailored_summary": 3-4 line professional summary for the top of the CV,
"tailored_skills": ordered list of the candidate's real skills, most relevant first,
"tailored_bullets": list of 5-8 rewritten experience/project bullets (from real CV content, action verb + impact),
"boost_tips": list of 4-6 concrete actions to boost THIS application (portfolio item, referral, certification, etc.),
"key_requirements": list of the 5-10 most important requirements of the posting, each an object with keys
 "requirement" (short), "met" ("yes", "partial" or "no") and "evidence" (what in the CV proves it, or what is missing),
"deadline": application deadline as YYYY-MM-DD if the posting states one, else "",
"salary_or_funding": salary / stipend / funding stated in the posting, else "",
"screening_answers": list of 5 objects with keys "question" and "answer": first-person answers (60-120 words, real CV facts)
 to the questions this application form most likely asks (e.g. why this company, why you, most relevant experience,
 availability/notice and remote setup, salary expectations phrased flexibly),
"ats_cv": a COMPLETE one-page ATS-friendly CV tailored to this posting, as an object with keys
 "name", "headline", "contact" (one line: email | phone | city, country | LinkedIn | GitHub, from the CV),
 "summary" (3-4 lines with the posting's keywords the candidate truly has),
 "skills" (list of 3-5 strings, each "Group: skill, skill, skill", most relevant group first),
 "experience" (list of objects with keys "title", "company", "location", "dates", "bullets" (1-4 strings, more for the
   roles that prove the plan); the roles your plan chose; the FIRST one is the strongest proof in your plan, even if it is older. COPY title, company and dates exactly
   from the CV, never merge two roles into one; only the bullets are rewritten, with the posting's vocabulary, action verb + result),
 "projects" (list of objects with keys "name", "bullets" — only if the CV has projects relevant to this posting, else []),
 "education" (list of objects with keys "degree", "school", "dates"; the in-progress engineering degree ONLY if the student rule allows it),
 "certifications" (list of strings, most relevant first), "languages" (list of strings),
"cover_letter": a complete, specific, warm but professional cover letter (250-350 words) that opens with "Dear {company} hiring team,",
 signed with the candidate's name from the CV, no placeholders like [Your Name] unless the CV has no name.
"""


def generate(job: Job, cv_text: str, cfg: dict) -> dict | None:
    """The apply kit, written from one of the 3 master CVs with the right letter strategy, then claim-checked:
    if the check finds invented numbers or employers, placeholders, studies on a job application, unconfirmed facts
    or generic phrases, the AI gets ONE retry with the exact list, and the better of the two is kept."""
    from . import opportunity, profile, resume, writing
    if not llm.available():
        return None
    typ = opportunity.opp_type({"title": job.title, "kind": job.kind, "category": job.category, "description": job.description})
    parts = writing.prompt_parts(job.category, typ, job.title)
    student = is_student(job.category, cfg, job.kind, job.title)
    prompt = PROMPT.format(
        student_rule=STUDENT_YES if student else STUDENT_NO, cv_version=parts["cv_version"],
        kind_note=parts["kind_note"], writing_steps=parts["writing_steps"],
        profile=cfg.get("profile", ""), cv=cv_text[:12000], kind=job.kind, category=job.category, title=job.title,
        company=job.company or "the selection committee", location=job.location or "n/a", mode=job.work_mode,
        desc=job.description[:9000], matched=", ".join(job.matched) or "none",
        missing=", ".join(job.missing) or "none",
    )
    p = profile.load()
    source = "\n".join([cfg.get("profile", ""), cv_text, job.title, job.company or "", job.description])
    name = (p.get("identity") or {}).get("name", "")
    bases = resume.base_cvs({}, p)
    terms = writing.pending_terms(profile.pending(p), cfg.get("profile", ""))

    job_line = f"{job.title} at {job.company or 'n/a'}"
    facts = cfg.get("profile", "") + "\n\nHER CV:\n" + cv_text[:12000]

    def checked(ai):
        """(kit with her real history, rule problems, unsupported sentences or None if the fact check could not run)"""
        if not isinstance(ai, dict):
            raise llm.LLMUnavailable("the answer was not a kit")
        if not student:
            ai = scrub_studies(ai)
        if isinstance(ai.get("ats_cv"), dict):
            ai["ats_cv"] = resume.lock(ai["ats_cv"], bases, student)   # real employers, titles and dates only
        return ai, writing.check(ai, source, name, student, terms), writing.fact_check(ai, facts, job_line)

    def badness(got):
        bad = got[2] or []
        return writing.errors(got[1]) + sum(writing.removable(b) for b in bad), len(got[1]) + len(bad)
    try:
        best = checked(llm.ask_json(prompt))
        if best[1] or best[2]:   # one retry with the exact problems; keep whichever has fewer
            found = best[1] + (best[2] or [])
            try:
                again = checked(llm.ask_json(prompt + writing.feedback(found)))
                if (again[2] is not None or best[2] is None) and badness(again) <= badness(best):
                    best = again
            except llm.LLMUnavailable:
                pass
        ai, _, bad = best
        ai = writing.strike(ai, bad or [], bases, student, parts["master"])   # whatever is still unsupported is taken out
        ai.update(student_ok=student, fact_checked=bad is not None, struck=[b for b in bad or [] if writing.removable(b)],
                  doubts=[b for b in bad or [] if not writing.removable(b)])
        return writing.stamp(ai, writing.check(ai, source, name, student, terms), parts["master"])
    except llm.LLMUnavailable as ex:
        print(f"    AI writing skipped: {ex}")
        return None


# Two CV versions (agreed with Dorra and her ChatGPT): one story per application, never everything at once.
CV_OPS = ("FINTECH & TECHNICAL OPERATIONS CV. Headline in this spirit (adapt to the role): 'Fintech Operations & "
          "Technical Support | Computer Science Graduate | PayPal Operations Experience'. Lead with the PayPal Europe "
          "operations work (through Transcom: disputes, account limitations, transaction investigations, escalations, "
          "mentoring colleagues across 3 teams, AHT / FCR / NPS), then troubleshooting, SQL / Python and product "
          "understanding. AI internships come after, shortly. Never say she was employed by PayPal directly, and "
          "never call the mentoring a manager / supervisor role.")
CV_AI = ("AI & DATA CV. Headline in this spirit (adapt to the role): 'Computer Science Graduate | Applied AI & Machine "
         "Learning | Python, SQL, Predictive Analytics'. Lead with the Enova Robotics predictive-maintenance and TAV "
         "Airports LSTM forecasting work, Python / SQL / ML / LLM / RAG skills and projects; the PayPal operations "
         "experience stays short (through Transcom: two roles, one bullet each). Do not present her as an experienced production LLM engineer.")
AI_CATEGORIES = ("🤖", "📊", "💻", "🔬", "🎓")


def cv_version(category: str) -> str:
    """AI, data, software and research roles get the AI & Data CV; everything else the Fintech & Technical Ops CV."""
    return CV_AI if str(category).startswith(AI_CATEGORIES) else CV_OPS


STUDENT_YES = ("She IS a student: say she is currently studying for an engineering degree at the school named in the "
               "profile (use its exact name, never a generic 'Polytechnic School') "
               "(alongside her Bachelor's in Computer Science) in the CV education section, the cover letter and the answers. "
               "Internships, research assistant roles and scholarships often require current student status.")
STUDENT_NO = ("This is a JOB application: do NOT mention that she is currently a student, the polytechnic school, "
              "an engineering degree in progress, studies, exams or class schedules anywhere (CV, cover letter, answers). "
              "Present her as a Computer Science graduate with professional experience. Education = Bachelor's only.")
STUDY_RE = re.compile(r"polytech|engineering degree|currently (studying|enrolled|pursuing)|student at|in progress|"
                      r"ongoing studies|my studies|alongside my studies|expected graduation|cycle d.ing", re.I)


KIND_NOTES = {
    "event": ("THIS IS A PROGRAM / EVENT APPLICATION (exchange, conference, summit, summer school, hackathon...), not a job. "
              "In \"cover_letter\" write a motivation letter / statement of purpose (300-400 words): why this program, what she "
              "will contribute, what she will learn, and how it serves her goals in AI, machine learning and fintech, plus how "
              "she will share what she learns in Tunisia. In \"screening_answers\" answer the essay questions such programs "
              "usually ask (motivation, leadership example, community impact, career goals, why you should be selected). "
              "In \"boost_tips\" include practical steps: deadline, documents (CV, passport, recommendation letters), and visa."),
    "fellowship": ("THIS IS A SCHOLARSHIP / FELLOWSHIP APPLICATION, not a job. In \"cover_letter\" write a personal statement "
                   "(400-500 words) about her academic and career goals in AI and fintech; in \"screening_answers\" answer typical "
                   "essay questions (leadership, networking, study plan, career plan, impact on Tunisia)."),
}


STUDENT_TITLES = re.compile(r"working student|werkstudent|student assistant|student job|student worker|"
                            r"student researcher|student ambassador|campus|graduate intern|thesis|tirocinio|stage", re.I)


def is_student(category: str, cfg: dict, kind: str = "", title: str = "") -> bool:
    if kind in ("internship", "fellowship", "event") or (title and STUDENT_TITLES.search(title)):
        return True
    for c in cfg.get("categories", []):
        if c.get("name") == category:
            return bool(c.get("student", c.get("kinds") != ["job"]))
    return False


def student_rule(category: str, cfg: dict, kind: str = "", title: str = "") -> str:
    return STUDENT_YES if is_student(category, cfg, kind, title) else STUDENT_NO


def mentions_studies(ai) -> bool:
    return bool(ai) and bool(STUDY_RE.search(json.dumps(ai, ensure_ascii=False)))


_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_TEXT_FIELDS = ("cover_letter", "tailored_summary", "fit_summary", "tailored_headline")


def _drop_study_sentences(text: str) -> str:
    return " ".join(x for x in _SENTENCE.split(text) if not STUDY_RE.search(x)).strip()


def scrub_studies(ai: dict | None) -> dict | None:
    """Last safety net for job applications (after one AI retry): drop in-progress studies from the CV's education
    list and remove any sentence that still mentions them from the letter and summaries."""
    if not ai:
        return ai
    cv = ai.get("ats_cv")
    if isinstance(cv, dict):
        if isinstance(cv.get("education"), list):
            cv["education"] = [e for e in cv["education"] if not STUDY_RE.search(json.dumps(e, ensure_ascii=False))]
        if isinstance(cv.get("summary"), str):
            cv["summary"] = _drop_study_sentences(cv["summary"])
    for k in _TEXT_FIELDS:
        if isinstance(ai.get(k), str) and STUDY_RE.search(ai[k]):
            # keep paragraph breaks in letters: clean each paragraph separately
            ai[k] = "\n".join(_drop_study_sentences(p) for p in ai[k].split("\n"))
    return ai


def _slug(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_")[:50]


def _listify(v) -> list[str]:
    if isinstance(v, list):
        return [str(x) if not isinstance(x, dict) else " — ".join(map(str, x.values())) for x in v]
    return [str(v)] if v else []


def write_docs(job: Job, ai: dict, out_dir: Path) -> list[Path]:
    """Writes the tailored CV and the cover letter as .docx files ready to upload."""
    import docx
    from docx.shared import Pt

    out_dir.mkdir(parents=True, exist_ok=True)
    base = "_".join(x for x in (_slug(job.company), _slug(job.title)) if x)
    files = []

    # Cover letter
    d = docx.Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(11)
    d.add_paragraph(date.today().strftime("%d %B %Y"))
    for para in str(ai.get("cover_letter", "")).split("\n"):
        if para.strip():
            d.add_paragraph(para.strip())
    p = out_dir / f"CoverLetter_{base}.docx"
    d.save(p)
    files.append(p)

    # Full ATS-friendly CV: one column, standard headings, plain bullets, no tables/images
    cvd = ai.get("ats_cv") or {}
    if cvd:
        p = out_dir / f"CV_{base}.docx"
        ats_cv_docx(cvd, p)
        files.append(p)
    return files


def ats_cv_docx(cv: dict, path: Path) -> None:
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    d = docx.Document()
    for s in d.sections:
        s.top_margin = s.bottom_margin = Cm(1.6)
        s.left_margin = s.right_margin = Cm(1.8)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    st.paragraph_format.space_after = Pt(2)

    def para(text="", bold=False, size=None, center=False, after=2, color=None):
        p = d.add_paragraph()
        p.paragraph_format.space_after = Pt(after)
        if center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(str(text))
        r.bold = bold
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = RGBColor.from_string(color)
        return p

    def heading(text):
        p = para(text.upper(), bold=True, size=11.5, after=3, color="1F3A8A")
        p.paragraph_format.space_before = Pt(8)

    def bullet(text):
        p = d.add_paragraph(str(text), style="List Bullet")
        p.paragraph_format.space_after = Pt(1)

    para(cv.get("name", ""), bold=True, size=18, center=True, after=0)
    if cv.get("headline"):
        para(cv["headline"], size=11.5, center=True, after=0)
    para(cv.get("contact", ""), size=9.5, center=True, after=4)
    if cv.get("summary"):
        heading("Professional Summary")
        para(cv["summary"])
    if cv.get("skills"):
        heading("Skills")
        for s in _listify(cv["skills"]):
            bullet(s)
    if cv.get("experience"):
        heading("Professional Experience")
        for e in cv["experience"]:
            if not isinstance(e, dict):
                bullet(e)
                continue
            p = para(f"{e.get('title', '')} — {e.get('company', '')}", bold=True, after=0)
            p.paragraph_format.space_before = Pt(4)
            para(" | ".join(x for x in (e.get("location", ""), e.get("dates", "")) if x), size=9.5, after=1, color="555555")
            for b in _listify(e.get("bullets")):
                bullet(b)
    if cv.get("projects"):
        heading("Projects")
        for pr in cv["projects"]:
            if isinstance(pr, dict):
                para(pr.get("name", ""), bold=True, after=0)
                for b in _listify(pr.get("bullets")):
                    bullet(b)
            else:
                bullet(pr)
    if cv.get("education"):
        heading("Education")
        for e in cv["education"]:
            if isinstance(e, dict):
                para(f"{e.get('degree', '')} — {e.get('school', '')}" + (f" ({e['dates']})" if e.get("dates") else ""))
            else:
                para(e)
    if cv.get("certifications"):
        heading("Certifications")
        for c in _listify(cv["certifications"]):
            bullet(c)
    if cv.get("languages"):
        heading("Languages")
        para(", ".join(_listify(cv["languages"])))
    d.save(path)


def basic_tips(job: Job) -> list[str]:
    """Used when no free AI key is configured."""
    tips = []
    if job.missing:
        tips.append("Add (only if true) these posting keywords to your CV: " + ", ".join(job.missing[:10]))
    tips.append("Copy the exact job title into your CV headline for this application.")
    tips.append("Put your 3 most relevant projects/experiences at the top, with numbers (%, time, users).")
    if job.kind == "fellowship":
        tips.append("Fellowships weigh motivation & impact: prepare a 1-page personal statement + 2 referees early.")
    return tips
