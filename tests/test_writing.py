"""Flous v2 phase 4: master CVs, letter strategies and the claim checker."""
from agent import tailor, writing

SOURCE = ("Dorra Bouallegue, based in Sousse, Tunisia. PayPal Europe operations through Transcom since Sep 2025, "
          "mentoring colleagues across 3 teams. Enova Robotics internship: predictive maintenance, 92% accuracy. "
          "TAV Airports: LSTM forecasting. Posting: 250 applicants, deadline 15 March 2027.")
GOOD = {"cover_letter": "Dear team,\nAt Transcom I resolve PayPal Europe cases and mentor colleagues across 3 teams. "
                        "At Enova Robotics my model reached 92% accuracy.\nDorra Bouallegue",
        "screening_answers": [{"question": "Why?", "answer": "I forecast passenger flows with LSTM models at TAV Airports."}],
        "ats_cv": {"name": "Dorra Bouallegue", "summary": "Operations and applied ML.",
                   "experience": [{"company": "Transcom (PayPal Europe)", "dates": "Sep 2025 - present", "bullets": ["Resolve cases"]},
                                  {"company": "Enova Robotics", "dates": "2024", "bullets": ["Built a model"]}]}}


def test_a_true_kit_passes():
    assert writing.check(GOOD, SOURCE, "Dorra Bouallegue", student_ok=False) == []


def test_invented_numbers_employers_and_placeholders_are_errors():
    bad = {**GOOD, "cover_letter": "I improved resolution time by 35% for [Company Name]. Dorra",
           "ats_cv": {**GOOD["ats_cv"], "experience": GOOD["ats_cv"]["experience"] + [{"company": "Google", "bullets": []}]}}
    got = {(i["what"], i["level"]) for i in writing.check(bad, SOURCE, "Dorra Bouallegue")}
    assert ("35%", "error") in got and ("[Company Name]", "error") in got and ("Google", "error") in got
    assert ("92%", "error") not in got                       # real number from the profile is fine


def test_generic_phrases_studies_name_and_unconfirmed_facts():
    kit = {"cover_letter": "I am thrilled to apply. I am currently studying at the polytechnic. As a Wave Research Fellow "
                           "I studied prompt injection.\nDorra",
           "ats_cv": {"name": "Dora B."}}
    terms = writing.pending_terms([{"id": "wave", "text": "Wave Research Fellowship 2026-27, research on LLM security",
                                    "terms": ["Wave Research"]},
                                   {"id": "cert", "text": "365 Data Science Foundations certificate"},
                                   {"id": "fr", "text": "Avoid France for the master's"}], SOURCE)
    assert terms == {"wave": ["Wave Research", "Wave Research Fellowship"], "cert": ["Data Science Foundations"]}   # never "France"
    got = writing.check(kit, SOURCE, "Dorra Bouallegue", student_ok=False, pending=terms)
    why = " | ".join(i["why"] for i in got)
    assert "generic phrase" in why and "studies in progress" in why and "unconfirmed fact (wave)" in why and "name should be" in why
    assert writing.check(kit, SOURCE, "Dorra Bouallegue", student_ok=True, pending=terms)  # still flags the others


def test_master_cv_and_strategy_choice():
    assert writing.master_for("💳 Fintech, payments & risk ops", "job", "KYC Operations Analyst") == "ops"
    assert writing.master_for("🤖 AI, LLM & AI operations", "job", "Junior ML Engineer") == "ai"
    assert writing.master_for("", "fellowship", "AI Safety Fellowship") == "research"
    assert writing.strategy_for("scholarship", "research", "Fully funded Master's in AI") == "masters"
    assert writing.strategy_for("job", "ops", "Payments Support") == "fintech"
    parts = writing.prompt_parts("", "conference", "NeurIPS travel grant")
    assert "CONFERENCE" in parts["kind_note"] and "RESEARCH" in parts["cv_version"] and "thrilled to apply" in parts["writing_steps"]


def test_generate_retries_once_with_the_exact_problems(monkeypatch):
    from agent.sources import Job
    calls = []

    def ask(prompt, **kw):
        calls.append(prompt)
        return {"cover_letter": "I cut costs by 40%. Dorra"} if len(calls) == 1 else {"cover_letter": "I mentor colleagues across 3 teams. Dorra"}
    monkeypatch.setattr(tailor.llm, "available", lambda: True)
    monkeypatch.setattr(tailor.llm, "ask_json", ask)
    monkeypatch.setattr(writing, "fact_check", lambda *a: [])
    job = Job(id="j1", title="Payments Operations Specialist", company="Acme", location="Remote", url="u", source="t",
              description="Handle disputes.", category="💳 Fintech, payments & risk ops")
    ai = tailor.generate(job, SOURCE, {"profile": SOURCE})
    assert len(calls) == 2 and '"40%"' in calls[1] and "FAILED THE CLAIM CHECK" in calls[1]
    assert ai["ready"] and ai["master"] == "ops" and ai["checks"] == []
    assert "{" not in calls[0].split("Return ONLY")[0].replace("{{", "")    # every placeholder filled


def test_voice_samples_are_style_only_and_a_plan_comes_first():
    v = writing.voice({"voice": {"samples": ["I like {simple} things."]}})
    assert "never take facts" in v and "I like (simple) things." in v
    steps = writing.prompt_parts("", "job", "Payments Analyst")["writing_steps"]
    assert steps.index("PLAN BEFORE") < steps.index("HER VOICE") < steps.index("HOW TO WRITE")
    assert tailor.PROMPT.index('"plan"') < tailor.PROMPT.index('"ats_cv"')


def test_unsupported_sentences_are_rewritten_once_then_removed(monkeypatch):
    from agent.sources import Job
    from tests.test_resume import BASES, ROLES
    calls = []

    def ask(prompt, **kw):
        calls.append(prompt)
        if "strict fact checker" in prompt:
            n = next(line.split(".")[0] for line in prompt.splitlines() if "ran weekly reviews" in line and line[0].isdigit())
            return {"bad": [{"id": n, "why": "no weekly reviews in the facts"}, {"id": 999, "why": "x"}]}
        return {"cover_letter": "Dear team,\nI mentored three PayPal teams. I ran weekly reviews for everyone. Dorra",
                "ats_cv": {"experience": [{"title": "Team Mentor", "company": "PayPal", "dates": "Feb 2026 – Sep 2026", "bullets": ["Mentored teams."]}]}}
    monkeypatch.setattr(tailor.llm, "available", lambda: True)
    monkeypatch.setattr(tailor.llm, "ask_json", ask)
    from agent import resume
    monkeypatch.setattr(resume, "base_cvs", lambda *a, **k: BASES)
    ai = tailor.generate(Job(id="j", title="Support", company="Acme", location="", url="u", source="t", description="x"), "cv", {"profile": SOURCE})
    assert len(calls) == 4 and "I ran weekly reviews" in calls[2]
    assert "weekly" not in ai["cover_letter"] and "I mentored three PayPal teams." in ai["cover_letter"]
    assert ai["fact_checked"] and ai["struck"][0]["where"] == "Cover letter"
    assert ai["ats_cv"]["experience"][0]["title"] == ROLES[1]["title"]


def test_fact_check_is_the_same_in_the_browser():
    import json
    import shutil
    import subprocess

    from tests.test_resume import BASES, ROOT
    if not shutil.which("node"):
        return
    ai = {"cover_letter": "Dear team,\n\nI did one real thing. I did one invented thing.\n\nDorra",
          "screening_answers": [{"question": "Why?", "answer": "I invented all of this."}],
          "ats_cv": {"summary": "She builds useful honest models.", "projects": [{"name": "P", "bullets": ["Made up."]}],
                     "experience": [{"title": "x", "company": "TAV Airports", "dates": "", "bullets": ["Invented bullet here."]}]}}
    c = writing.claims(ai)
    bad = [x for x in c if "nvented" in x["what"] or x["what"] == "Made up."]
    js = (f"const R=require({json.dumps(str(ROOT / 'extension' / 'resume.js'))}),ai={json.dumps(ai)};"
          f"process.stdout.write(JSON.stringify([R.claims(ai),R.strike(ai,{json.dumps(bad)},{json.dumps(BASES)},false)]))")
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    mine = writing.strike(ai, bad, BASES, False)
    assert out == [c, mine] and mine["ats_cv"]["experience"][0]["bullets"] == ["Base tav."] and mine["screening_answers"] == []


def test_stretched_wording_stays_in_the_letter_but_not_in_the_cv():
    letter = {"where": "Cover letter", "what": "I know this very well.", "level": "stretch"}
    bullet = {"where": "CV · PayPal", "what": "Did it very well.", "level": "stretch"}
    assert not writing.removable(letter) and writing.removable(bullet) and writing.removable({**letter, "level": "invented"})
    ai = {"cover_letter": "Hello. I know this very well.", "ats_cv": {"summary": "I know this very well."}}
    assert writing.strike(ai, [letter], {}, False) is ai
    gone = writing.strike(ai, [{**letter, "where": "CV summary"}], {"ops": {"summary": "Own words."}}, False, "ops")
    assert gone["ats_cv"]["summary"] == "Own words."
