"""Dorra's living profile (cv/profile.yaml, kept encrypted in cv.enc): the single source of truth that every CV,
cover letter and eligibility check is written from.

Only items marked confirmed: true ever reach the AI. Unconfirmed ones ("pending") are shown on the dashboard's
Profile page for her to approve. Every apply kit records the profile version it was written with, so a kit made
from an older profile can be spotted and regenerated.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "cv" / "profile.yaml"
OLD_FILE = ROOT / "cv" / "profile.txt"

_current = {"version": ""}


def load(path: Path = FILE) -> dict:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def _ok(item) -> bool:
    return isinstance(item, dict) and item.get("confirmed") is True


def text(p: dict) -> str:
    """The profile as the AI reads it: confirmed facts only, achievements as problem -> part -> tools -> result."""
    if not p:
        return ""
    ident = p.get("identity") or {}
    out = [f"{ident.get('name', '')}, based in {ident.get('base', '')}. Citizenship: {ident.get('citizenship', '')}. "
           f"Languages: {ident.get('languages', '')}.", "", "VERIFIED FACTS (use only these; never add others):"]
    out += [f"- {f.get('text', '')}" + (f" [{f['use']}]" if f.get("use") else "")
            for f in p.get("facts") or [] if _ok(f)]
    out += ["", "ACHIEVEMENT BANK (true stories to build letters from; keep numbers exactly as written):"]
    for a in p.get("achievements") or []:
        if _ok(a):
            parts = [f"{k}: {a[k]}" for k in ("problem", "role", "tools", "result", "proof") if a.get(k)]
            out.append(f"- [{a.get('id', '')}] {a.get('title', '')}. " + " | ".join(parts))
    certs = [c.get("name", "") for c in p.get("certifications") or [] if _ok(c)]
    if certs:
        out += ["", "CERTIFICATIONS: " + "; ".join(certs)]
    skills = p.get("skills") or {}
    if skills:
        out += ["", "SKILLS (from her CV):"] + [f"- {k.replace('_', ' ')}: {', '.join(map(str, v))}" for k, v in skills.items()]
    prefs = p.get("preferences") or {}
    if prefs:
        out += ["", "PREFERENCES:"] + [f"- {k}: {v}" for k, v in prefs.items()]
    if p.get("guidance"):
        out += ["", "GUIDANCE: " + " ".join(str(p["guidance"]).split())]
    return "\n".join(out).strip()


def version(p: dict) -> str:
    """Changes whenever anything the AI can use changes (not when only pending items change)."""
    t = text(p)
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:8] if t else ""


def pending(p: dict) -> list[dict]:
    """Facts waiting for her approval (never used on applications)."""
    return [{"id": x.get("id", ""), "text": x.get("text", ""), "source": x.get("source", ""), "terms": x.get("terms") or []}
            for x in p.get("pending") or [] if isinstance(x, dict) and not x.get("confirmed")]


def for_ai() -> tuple[str, str]:
    """(profile text, version) for this run: profile.yaml if present, else the older profile.txt."""
    p = load()
    if p:
        t, v = text(p), version(p)
    elif OLD_FILE.exists():
        t = OLD_FILE.read_text(encoding="utf-8")
        v = hashlib.sha256(t.encode("utf-8")).hexdigest()[:8]
    else:
        t, v = "", ""
    _current["version"] = v
    return t, v


def current_version() -> str:
    return _current["version"]


def for_dashboard() -> dict:
    """What the Profile page shows: the confirmed profile, what is waiting for approval, and the version."""
    p = load()
    if not p:
        return {}
    return {"version": version(p), "text": text(p), "pending": pending(p)}
