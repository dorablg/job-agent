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
    job = Job(id="j1", title="Payments Operations Specialist", company="Acme", location="Remote", url="u", source="t",
              description="Handle disputes.", category="💳 Fintech, payments & risk ops")
    ai = tailor.generate(job, SOURCE, {"profile": SOURCE})
    assert len(calls) == 2 and '"40%"' in calls[1] and "FAILED THE CLAIM CHECK" in calls[1]
    assert ai["ready"] and ai["master"] == "ops" and ai["checks"] == []
    assert "{" not in calls[0].split("Return ONLY")[0].replace("{{", "")    # every placeholder filled
