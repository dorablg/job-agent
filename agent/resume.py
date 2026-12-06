"""Her CV as structured data (the `resume:` section of cv/profile.yaml), so every CV is built from clean, current
facts instead of text scraped from an old PDF.

  * base_cvs(): the 3 master CVs (ai / ops / research) in the same shape as an apply kit's "ats_cv", ready for the
    LaTeX-style PDF renderer (extension/resume.js) when a posting has no tailored CV yet.
  * text(): the full CV as clean plain text. It replaces the PDF extraction ("T eam Mentor", "reductionin") as what
    the AI, the ATS keyword check and the claim checker read.
"""
from __future__ import annotations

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
                                       a.get("linkedin"), a.get("github")) if x)


def _clean(entries: list | None, keys: tuple[str, ...]) -> list[dict]:
    return [{k: e.get(k) for k in keys if e.get(k)} for e in entries or [] if isinstance(e, dict)]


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
        "experience": _clean(r.get("experience"), ("title", "company", "location", "dates", "bullets")),
        "projects": _clean(r.get("projects"), ("name", "role", "tech", "dates", "bullets")),
        "education": _clean(r.get("education"), ("degree", "school", "location", "dates")),
        "certifications": list(r.get("certifications") or []),
        "languages": [s.strip() for s in langs.split(",")] if isinstance(langs, str) else list(langs),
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
