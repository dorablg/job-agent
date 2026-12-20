"""Her CV as structured data (the `resume:` section of cv/profile.yaml), so every CV is built from clean, current
facts instead of text scraped from an old PDF.

  * base_cvs(): the 3 master CVs (ai / ops / research) in the same shape as an apply kit's "ats_cv", ready for the
    LaTeX-style PDF renderer (extension/resume.js) when a posting has no tailored CV yet.
  * text(): the full CV as clean plain text. It replaces the PDF extraction ("T eam Mentor", "reductionin") as what
    the AI, the ATS keyword check and the claim checker read.
"""
from __future__ import annotations

import re

from . import profile

ORDER = {   # section order for each master CV
    "ops": ["summary", "experience", "skills", "projects", "education", "certifications", "languages"],
    "ai": ["summary", "experience", "projects", "skills", "education", "certifications", "languages"],
    "research": ["summary", "education", "experience", "projects", "skills", "certifications", "languages"],
}


def data(p: dict | None = None) -> dict:
    p = profile.load() if p is None else p
    r = p.get("resume") if isinstance(p, dict) else None
    return r if isinstance(r, dict) and r.get("experience") else {}


def contact(applicant: dict) -> str:
    a = applicant or {}
    return " | ".join(str(x) for x in (a.get("email"), a.get("phone"), a.get("location"),
                                       a.get("portfolio"), a.get("linkedin"), a.get("github")) if x)


def _clean(entries: list | None, keys: tuple[str, ...], master: str = "") -> list[dict]:
    """Entries for one master CV: `only: [...]` limits an entry to some CVs; `student: true` (studies in progress)
    appears only on the research CV, which is the one used for fellowships, scholarships and conferences."""
    out = []
    for e in entries or []:
        if not isinstance(e, dict) or (master and e.get("only") and master not in e["only"]):
            continue
        if master and e.get("student") and master != "research":
            continue
        out.append({k: e.get(k) for k in keys if e.get(k)})
    return out


MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _when(part: str) -> str:
    """'Sep 2025' -> '2025-09', '2022' -> '2022', anything else -> ''."""
    part = part.strip()
    m = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$", part)
    if m and m.group(1).lower() in MONTHS:
        return f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}"
    return part if re.fullmatch(r"\d{4}", part) else ""


def span(dates: str) -> dict:
    """'Feb 2026 – Sep 2026' -> {'start': '2026-02', 'end': '2026-09', 'current': False}; 'Present' -> current."""
    a, _, b = re.sub(r"\s*[–—]\s*|\s+-\s+", "|", str(dates or "").strip()).partition("|")
    current = bool(re.match(r"present|now|ongoing", b.strip(), re.I))
    return {"start": _when(a), "end": "" if current else _when(b), "current": current}


def history(p: dict | None = None) -> dict:
    """Her exact work and education history for application forms (one entry per role, newest first)."""
    r = data(p)
    if not r:
        return {}
    work = [{"title": e.get("title", ""), "company": e.get("company", ""), "location": e.get("location", ""),
             "dates": e.get("dates", ""), **span(e.get("dates", "")), "summary": " ".join(e.get("bullets") or [])}
            for e in r.get("experience") or []]
    edu = [{"school": e.get("school", ""), "degree": e.get("degree", ""), "location": e.get("location", ""),
            "dates": e.get("dates", ""), **span(e.get("dates", "")), "in_progress": bool(e.get("student"))}
           for e in r.get("education") or []]
    return {"work": work, "education": edu,
            "projects": [{"name": e.get("name", ""), "role": e.get("role", ""), "dates": e.get("dates", "")} for e in r.get("projects") or []],
            "skills": sorted({i.strip() for lines in (r.get("skills") or {}).values() for line in lines
                              for i in str(line).partition(":")[2].split(",") if i.strip()}, key=str.lower),
            "certifications": list(r.get("certifications") or []), "languages": r.get("languages", "")}


def base_cv(master: str, r: dict, applicant: dict, name: str = "") -> dict:
    a = applicant or {}
    full = name or f"{a.get('first_name', '')} {a.get('last_name', '')}".strip()
    skills = r.get("skills") or {}
    langs = r.get("languages") or ""
    return {
        "name": full,
        "headline": (r.get("headlines") or {}).get(master, ""),
        "contact": contact(a),
        "summary": " ".join(str((r.get("summaries") or {}).get(master, "")).split()),
        "skills": list(skills.get(master) or next(iter(skills.values()), []) if isinstance(skills, dict) else skills),
        "experience": _clean(r.get("experience"), ("title", "company", "location", "dates", "bullets"), master),
        "projects": _clean(r.get("projects"), ("name", "role", "tech", "dates", "bullets"), master),
        "education": _clean(r.get("education"), ("degree", "school", "location", "dates"), master),
        "certifications": list(r.get("certifications") or []),
        "languages": [x.strip() for x in re.split(r",(?![^()]*\))", langs)] if isinstance(langs, str) else list(langs),
        "order": ORDER.get(master, ORDER["ai"]),
    }


def base_cvs(applicant: dict, p: dict | None = None) -> dict:
    r = data(p)
    if not r:
        return {}
    name = ((p or profile.load()).get("identity") or {}).get("name", "")
    return {m: base_cv(m, r, applicant, name) for m in ORDER}


def text(p: dict | None = None) -> str:
    """The whole CV (every entry, every skill group) as clean text for the AI and the keyword check."""
    p = profile.load() if p is None else p
    r = data(p)
    if not r:
        return ""
    ident = p.get("identity") or {}
    out = [ident.get("name", ""), ident.get("base", ""), "", "SUMMARY"]
    out += [" ".join(str(s).split()) for s in (r.get("summaries") or {}).values()][:1]
    out += ["", "PROFESSIONAL EXPERIENCE"]
    for e in r.get("experience") or []:
        out.append(f"{e.get('title', '')}, {e.get('company', '')}, {e.get('dates', '')}")
        out += [f"- {b}" for b in e.get("bullets") or []]
    out += ["", "PROJECTS"]
    for e in r.get("projects") or []:
        out.append(f"{e.get('name', '')}, {e.get('role', '')} ({e.get('tech', '')}), {e.get('dates', '')}")
        out += [f"- {b}" for b in e.get("bullets") or []]
    out += ["", "EDUCATION"] + [f"{e.get('degree', '')}, {e.get('school', '')}, {e.get('dates', '')}"
                                for e in r.get("education") or []]
    out += ["", "CERTIFICATIONS"] + [f"- {c}" for c in r.get("certifications") or []]
    groups: dict[str, list[str]] = {}
    for lines in (r.get("skills") or {}).values():
        for line in lines:
            head, _, items = str(line).partition(":")
            groups.setdefault(head.strip(), [])
            groups[head.strip()] += [i.strip() for i in items.split(",") if i.strip() not in groups[head.strip()]]
    out += ["", "SKILLS"] + [f"{k}: {', '.join(v)}" for k, v in groups.items()]
    out += ["", "LANGUAGES", str(r.get("languages") or "")]
    return "\n".join(out).strip()


# ---------------------------------------------------------------- locked history
def _words(s) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(s or "").lower())


_GENERIC = {"the", "and", "for", "through", "via", "of", "in", "ai", "intern", "internship", "research", "fellowship",
            "winter", "web", "development", "robotics", "airports", "europe", "eu", "mea", "market", "inc", "ltd"}


def _roles(entry: dict, real: list[dict]) -> list[int]:
    """Which real role(s) an AI-written entry is about: [] = none (invented), 2+ = it merged several roles."""
    mine = set(_words(entry.get("company"))) - _GENERIC
    same = [i for i, r in enumerate(real) if mine & (set(_words(r.get("company"))) - _GENERIC)]
    if len(same) < 2:
        return same
    exact = [i for i in same if span(entry.get("dates", "")) == span(real[i].get("dates", ""))]
    title = set(_words(entry.get("title"))) - _GENERIC
    own = {i: set(_words(real[i].get("title"))) - _GENERIC
           - set().union(*(set(_words(real[j].get("title"))) for j in same if j != i)) for i in same}
    named = [i for i in same if own[i] & title]
    if len(named) > 1 or (len(exact) == 1 and named and named != exact):
        return same
    return exact if len(exact) == 1 else same


def lock(cv: dict | None, bases: dict, student_ok: bool = False) -> dict | None:
    """Her history exactly as in the profile: the AI chooses which roles to show, their order and the bullets, but the
    employer, title, place and dates are always copied. Entries that match no real role are dropped. Two roles merged
    into one are split again (with the profile's own bullets), and roles at one company always appear together, so a
    promotion stays visible. Her two latest employers are always there, so no CV shows a gap. Education is copied too. The same rules run in the browser (lockCv in extension/resume.js)."""
    real: list[dict] = []
    for b in (bases or {}).values():
        real += [e for e in b.get("experience") or [] if not any((e.get("title"), e.get("company")) == (x.get("title"), x.get("company")) for x in real)]
    if not isinstance(cv, dict) or not real:
        return cv
    order, bullets = [], {}
    for e in cv.get("experience") or []:
        if not isinstance(e, dict):
            continue
        got = _roles(e, real)
        for i in got:
            if i not in order:
                order.append(i)
                bullets[i] = []
        if len(got) == 1:
            raw = e.get("bullets") or []
            bullets[got[0]] += [str(b) for b in (raw if isinstance(raw, list) else [raw]) if str(b).strip()]
    if not order:
        order = list(range(len(real)))
        bullets = {i: [] for i in order}
    recent = list(dict.fromkeys(e.get("company") for e in real))[:2]   # her two latest employers are never left out: no gaps
    order += [i for i, e in enumerate(real) if e.get("company") in recent and i not in order]
    final = []
    for i in order:
        if i in final:
            continue
        final += [j for j, r in enumerate(real) if r.get("company") == real[i].get("company")]
    edu = ((bases.get("research") if student_ok else bases.get("ai")) or next(iter(bases.values()))).get("education") or []
    return {**cv, "experience": [{**real[i], "bullets": bullets.get(i) or list(real[i].get("bullets") or [])} for i in final],
            "education": [dict(e) for e in edu] or cv.get("education") or []}


def repeats(letter: str, cv: dict | None, n: int = 8) -> list[str]:
    """Runs of 8+ words the letter copies from the CV's bullets (a letter should add something, not repeat the CV)."""
    words, out = _words(letter), []
    grams = set()
    for e in [x for k in ("experience", "projects") for x in (cv or {}).get(k) or [] if isinstance(x, dict)]:
        for b in e.get("bullets") or []:
            w = _words(b)
            grams |= {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}
    i = 0
    while i <= len(words) - n:
        g = " ".join(words[i:i + n])
        if g in grams:
            out.append(g)
            i += n
        else:
            i += 1
    return out
