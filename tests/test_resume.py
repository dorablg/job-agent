"""Her CV as structured data (cv/profile.yaml `resume:`) and the LaTeX-style PDF engine (extension/resume.js)."""
import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from agent import dashboard, resume

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
APPLICANT = {"first_name": "Dorra", "last_name": "Bouallegue", "email": "dorra@example.com", "phone": "+216 00 000 000",
             "location": "Sousse, Tunisia", "linkedin": "https://linkedin.com/in/example", "github": "https://github.com/example"}
PROFILE = {
    "identity": {"name": "Dorra Bouallegue", "base": "Sousse, Tunisia"},
    "resume": {
        "headlines": {"ops": "Fintech Operations", "ai": "Applied ML", "research": "Applied ML research"},
        "summaries": {"ops": "Resolves  PayPal Europe\n cases.", "ai": "Builds ML models.", "research": "Studies models."},
        "experience": [{"title": "Team Mentor", "company": "PayPal Europe (through Transcom)", "dates": "Sep 2025 – Present",
                        "bullets": ["Own complex cases end to end.", "Mentor 3 teams."]},
                       {"title": "AI Intern", "company": "Enova Robotics", "dates": "Feb 2025 – Jun 2025",
                        "bullets": ["Trained SVM and Random Forest models, contributing to a 30% reduction in errors."]}],
        "projects": [{"name": "Call-Centre Monitoring System", "tech": "MERN, WebRTC", "dates": "2024", "bullets": ["Led 17 people."]}],
        "education": [{"degree": "Bachelor's Degree in Computer Science", "school": "ISIMa", "dates": "2022 – 2025"}],
        "certifications": ["NVIDIA: AI for Predictive Maintenance", "Google: Gen AI Fundamentals"],
        "skills": {"ops": ["Operations: Case Management, Escalation"], "ai": ["Machine Learning: TensorFlow, LLMs"],
                   "research": ["Methods: Forecasting"]},
        "languages": "Arabic (native), French (advanced), English (C1)",
    },
}


def test_three_master_cvs_from_the_profile():
    cvs = resume.base_cvs(APPLICANT, PROFILE)
    assert set(cvs) == {"ai", "ops", "research"}
    ops = cvs["ops"]
    assert ops["name"] == "Dorra Bouallegue" and ops["summary"] == "Resolves PayPal Europe cases."
    assert ops["skills"] == ["Operations: Case Management, Escalation"] and ops["order"][1] == "experience"
    assert cvs["research"]["order"][1] == "education"
    assert ops["languages"] == ["Arabic (native)", "French (advanced)", "English (C1)"]
    assert "dorra@example.com" in ops["contact"]
    assert resume.base_cvs(APPLICANT, {"identity": {}}) == {}       # no resume section: nothing (old CV text is used)


def test_clean_cv_text_for_the_ai():
    t = resume.text(PROFILE)
    assert "Team Mentor, PayPal Europe (through Transcom), Sep 2025 – Present" in t
    assert "- Mentor 3 teams." in t and "Machine Learning: TensorFlow, LLMs" in t and "T eam" not in t


def test_dashboard_inlines_the_pdf_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(dashboard, "SITE", tmp_path)
    monkeypatch.setenv("DASHBOARD_PASSWORD", "pw-123")
    html = dashboard.build({}, "cv text", {"categories": []}, searches=[]).read_text(encoding="utf-8")
    assert "var FLOUS_RESUME" in html and "/*__RESUME_JS__*/" not in html


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_latex_style_pdf_is_one_page_and_readable_by_an_ats(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    data = tmp_path / "cv.json"
    data.write_text(json.dumps({"cv": resume.base_cvs(APPLICANT, PROFILE)["ops"], "applicant": APPLICANT}), encoding="utf-8")
    out = tmp_path / "cv.pdf"
    r = subprocess.run([NODE, str(ROOT / "tests" / "js" / "resume_test.js"), str(data), str(out)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr + r.stdout
    reader = pypdf.PdfReader(io.BytesIO(out.read_bytes()))
    text = " ".join(reader.pages[0].extract_text().split())
    assert len(reader.pages) == 1 and reader.metadata.title == "Dorra Bouallegue - CV"
    for words in ("PayPal Europe (through Transcom)", "Sep 2025 – Present", "Own complex cases end to end.",
                  "EXPERIENCE", "Operations: Case Management, Escalation", "30% reduction", "Arabic (native)"):
        assert words in text, words


def test_dates_for_application_forms():
    assert resume.span("Feb 2026 – Sep 2026") == {"start": "2026-02", "end": "2026-09", "current": False}
    assert resume.span("Nov 2026 – Present") == {"start": "2026-11", "end": "", "current": True}
    assert resume.span("Sep 2022 - Jun 2025")["end"] == "2025-06"


def test_entries_for_each_master_cv_and_the_form_history():
    p = {**PROFILE, "resume": {**PROFILE["resume"],
         "projects": PROFILE["resume"]["projects"] + [{"name": "Fintech course", "only": ["ops"], "bullets": ["x"]}],
         "education": [{"degree": "Engineer's degree (in progress)", "school": "Polytechnique", "dates": "2026 – Present",
                        "student": True}] + PROFILE["resume"]["education"]}}
    cvs = resume.base_cvs(APPLICANT, p)
    assert [e["school"] for e in cvs["ops"]["education"]] == ["ISIMa"]                  # no studies on job CVs
    assert [e["school"] for e in cvs["research"]["education"]] == ["Polytechnique", "ISIMa"]
    assert "Fintech course" in [x["name"] for x in cvs["ops"]["projects"]]
    assert "Fintech course" not in [x["name"] for x in cvs["ai"]["projects"]]
    h = resume.history(p)
    assert h["work"][0]["company"] == "PayPal Europe (through Transcom)" and h["work"][0]["current"] is True
    assert h["work"][1]["start"] == "2025-02" and h["work"][1]["end"] == "2025-06"
    assert h["education"][0]["in_progress"] is True and "TensorFlow" in h["skills"]


ROLES = [{"title": "AI Research Fellow", "company": "Wave Winter Research Fellowship (Wave Research)", "dates": "Nov 2026 – Present", "bullets": ["Base wave."]},
         {"title": "Team Mentor, PayPal EU Market", "company": "PayPal (through Transcom)", "dates": "Feb 2026 – Sep 2026", "bullets": ["Base mentor."]},
         {"title": "PayPal Account Specialist, MEA Market", "company": "PayPal (through Transcom)", "dates": "Sep 2025 – Jan 2026", "bullets": ["Base cases."]},
         {"title": "AI Intern, Time-Series Forecasting", "company": "TAV Airports", "dates": "Jun 2024 – Aug 2024", "bullets": ["Base tav."]}]
BSC = {"degree": "BSc in Computer Science", "school": "ISIMa"}
BASES = {"ai": {"experience": ROLES, "education": [BSC]},
         "research": {"experience": ROLES, "education": [{"degree": "Engineer's Degree (in progress)", "school": "EPS"}, BSC]}}


def _cv(*entries):
    return {"name": "D", "experience": [dict(zip(("title", "company", "dates", "bullets"), e, strict=True)) for e in entries],
            "education": [{"degree": "Invented MSc"}]}


LOCK_CASES = [
    # (what the AI wrote, student?, expected roles and bullets)
    (_cv(("Data Analytics Intern", "TAV Airports", "2023 - 2024", ["Forecast demand."])), False,
     [("AI Intern, Time-Series Forecasting", "Jun 2024 – Aug 2024", ["Forecast demand."])]),
    (_cv(("Account Specialist & Team Mentor", "Transcom for PayPal", "Sep 2025 – Sep 2026", ["Did both."])), False,
     [("Team Mentor, PayPal EU Market", "Feb 2026 – Sep 2026", ["Base mentor."]),
      ("PayPal Account Specialist, MEA Market", "Sep 2025 – Jan 2026", ["Base cases."])]),
    (_cv(("Team Mentor", "PayPal Europe — Transcom", "Feb 2026 - Sep 2026", ["Mentored."]), ("CEO", "Google", "2020", ["Ran it."])), True,
     [("Team Mentor, PayPal EU Market", "Feb 2026 – Sep 2026", ["Mentored."]),
      ("PayPal Account Specialist, MEA Market", "Sep 2025 – Jan 2026", ["Base cases."])]),
]


@pytest.mark.parametrize(("cv", "student", "want"), LOCK_CASES)
def test_history_is_locked_the_same_way_in_python_and_the_browser(cv, student, want):
    got = resume.lock(cv, BASES, student)
    shown = [(e["title"], e["dates"], e["bullets"]) for e in got["experience"]]
    assert shown[:len(want)] == want
    assert {"Wave Winter Research Fellowship (Wave Research)", "PayPal (through Transcom)"} <= {e["company"] for e in got["experience"]}   # no gap
    assert len(got["education"]) == (2 if student else 1) and "Invented" not in json.dumps(got)
    assert resume.lock(got, BASES, student) == got                     # running it again changes nothing
    if NODE:
        js = (f"const R=require({json.dumps(str(ROOT / 'extension' / 'resume.js'))});"
              f"process.stdout.write(JSON.stringify(R.lockCv({json.dumps(cv)},{json.dumps(BASES)},{json.dumps(student)})))")
        r = subprocess.run([NODE, "-e", js], capture_output=True, text=True, encoding="utf-8", check=True)
        assert json.loads(r.stdout) == got


def test_letter_that_copies_the_cv_is_noticed():
    cv = {"experience": [{"bullets": ["Investigated disputes, account limitations and transaction issues through transaction histories."]}]}
    assert resume.repeats("I investigated disputes, account limitations and transaction issues through transaction histories.", cv)
    assert resume.repeats("Disputes taught me to read a history before judging it.", cv) == []
