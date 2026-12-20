"""Career refocus: no front-office customer service, paid internships only, contract & freelance work first."""
import pytest

from agent import main, match, sources
from tests.conftest import make_job

CV = "Python SQL machine learning TensorFlow pandas Docker data annotation"


def test_yaml_yes_is_understood_as_the_word_yes():
    assert match._yes_no([True, "check", False, "Yes"]) == ["yes", "check", "no", "yes"]


@pytest.mark.parametrize("title", ["Receptionist", "Telesales Executive", "Cold Caller (remote)", "Front Desk Agent"])
def test_sales_and_front_desk_titles_are_excluded(cfg, title):
    assert match.title_excluded(title, cfg)


@pytest.mark.parametrize("title", ["Technical Support Engineer", "Application Support Analyst", "Junior Data Analyst",
                                   "Customer Support Engineer (API)", "AI Data Quality Analyst"])
def test_technical_roles_are_kept(cfg, title):
    assert not match.title_excluded(title, cfg)


@pytest.mark.parametrize("text,emp", [
    ("Employment type: freelance hourly contract. Pay: $50/hr", "contract"),
    ("6-month contract role, fully remote", "contract"),
    ("Part-time contract, 20 hours per week", "part-time"),
    ("Permanent full-time position", "full-time"),
    ("We offer a great employment contract and full-time hours", "full-time"),
])
def test_contract_detection(text, emp):
    assert match.detect_employment(text) == emp


def test_unpaid_internships_are_dropped_but_paid_ones_kept(cfg):
    unpaid = make_job(id="u", kind="internship", title="Data Science Intern", description="This is an unpaid internship.")
    paid = make_job(id="p", kind="internship", title="Data Science Intern", description="Paid internship, €1,200 per month.")
    assert not match.passes_filters(unpaid, cfg)
    assert match.passes_filters(paid, cfg)


def test_remote_contract_lands_in_the_contract_category(cfg):
    j = make_job(id="c", title="Python Developer", location="Remote (worldwide)", work_mode="remote",
                 description="Employment type: freelance hourly contract (paid weekly). Pay: $60-90/hr. Remote. "
                             "Review AI-written Python code from anywhere.")
    out = match.score_jobs([j], CV, cfg)
    assert out and out[0].category.startswith(("💵", "💻")) and out[0].employment == "contract"


def test_alignerr_keeps_open_roles_and_drops_local_senior_or_language_ones(monkeypatch):
    rows = [
        {"id": "1", "title": "AI Data Quality Analyst", "description": "Review AI outputs from anywhere.", "pay": "$40-120/hr", "applyUrl": "/jobs/1"},
        {"id": "2", "title": "French Workspace Evaluator", "description": "Native French speaker in Paris? Get paid", "pay": "$15/hr"},
        {"id": "3", "title": "Principal Python Engineer", "description": "Senior engineers", "pay": "$90/hr"},
        {"id": "4", "title": "Japanese Voice AI Evaluator", "description": "Native speakers", "pay": "$20/hr"},
        {"id": "5", "title": "ML Engineer", "description": "ML engineers in Warsaw — get paid", "pay": "$90/hr"},
        {"id": "6", "title": "AI Data Quality Analyst", "description": "Same role, another post.", "pay": "$40/hr"},
    ]
    monkeypatch.setattr(sources, "_get", lambda url, **kw: {"jobs": rows})
    out = sources.alignerr(None, {"searches": ["a", "b"]})
    assert [j.id for j in out] == ["alignerr-1"]
    assert out[0].url == "https://www.alignerr.com/jobs/1" and out[0].salary == "$40-120/hr"
    assert match.detect_employment(out[0].description) == "contract"


def test_prune_removes_sales_unpaid_and_unreachable_but_not_curated_programmes(cfg):
    listings = {
        "x-sales": {"title": "Telesales Executive", "description": "Cold calls.", "mode": "remote", "location": "Remote"},
        "x-tech": {"title": "Technical Support Engineer", "description": "Linux, APIs.", "mode": "remote", "location": "Remote"},
        "x-uc3m": {"title": "Master in Big Data Analytics — Universidad Carlos III de Madrid", "source": "Curated (web research)",
                   "kind": "fellowship", "description": "Programme."},
        "x-unpaid": {"title": "AI Intern", "kind": "internship", "description": "This is an unpaid internship."},
        "x-london": {"title": "Data Analyst", "kind": "job", "mode": "onsite", "location": "London, UK",
                     "description": "Office based."},
        "x-hack": {"title": "AI hackathon", "kind": "event", "description": "Online."},
    }
    main.prune(listings, cfg, "2026-11-18")
    assert sorted(listings) == ["x-london", "x-tech", "x-uc3m"]   # on-site abroad stays: she searches the whole world


@pytest.mark.parametrize("kind,mode,loc,text,ok", [
    ("job", "onsite", "Sousse, Tunisie", "CDI", False),   # remote only now (ChatGPT plan, Dec 2026)
    ("job", "hybrid", "Tunis", "", False),
    ("job", "remote", "Worldwide", "Work from anywhere", True),
    ("job", "remote", "Remote", "EMEA team", True),
    ("job", "remote", "United States", "Must reside in the US", False),
    ("job", "onsite", "London, UK", "Office based", False),
    ("job", "onsite", "Dublin, Ireland", "Visa sponsorship is available for this role", True),   # abroad with sponsorship: wanted since 20 Dec 2026
    ("internship", "onsite", "Paris, France", "Alternance, rythme 3 jours / 2 jours", False),
    ("fellowship", "onsite", "London", "Scholarship", True),
])
def test_only_what_she_can_take_from_tunisia(kind, mode, loc, text, ok):
    assert match.from_tunisia(kind, mode, loc, text) is ok


def test_good_customer_support_is_kept_and_bad_is_not(cfg):
    def job(title, desc, loc="Remote (EMEA)"):
        return make_job(id=title, title=title, location=loc, work_mode="remote",
                        description=desc + " Fully remote, EMEA. French and English.")
    good = [job("Payments Support Specialist (French speaking)", "Help merchants of our fintech payments platform."),
            job("Customer Support Representative - French", "Support users of our SaaS software app."),
            job("Disputes & Chargebacks Associate", "Card payments disputes at a digital bank.")]
    bad = [job("Telesales Representative", "Sell our software."),
           job("Customer Service Advisor", "Answer calls for our furniture showroom and garden shop.")]
    out = {j.title: j for j in match.score_jobs(good + bad, CV, cfg)}
    assert all(g.title in out for g in good), sorted(out)
    assert not any(b.title in out for b in bad)
    assert out["Payments Support Specialist (French speaking)"].category.startswith(("💳", "🛠️"))


def test_events_are_not_listed(cfg):
    ev = make_job(id="e", kind="event", title="GDG DevFest AI workshop", location="Online", work_mode="remote",
                  description="Free AI hackathon and workshop with Google.")
    assert match.score_jobs([ev], CV, cfg) == []


def test_gmail_retries_emails_the_ai_could_not_read(tmp_path, monkeypatch):
    import json as _json
    from agent import gmail
    monkeypatch.setattr(gmail, "SEEN", tmp_path / "seen.json")
    gmail.SEEN.write_text(_json.dumps({"ids": ["a", "b", "c"], "last": "2026-11-19", "prev_last": "2026-11-10"}))
    def boom(*a, **k):
        raise gmail.llm.LLMUnavailable("busy")
    monkeypatch.setattr(gmail.llm, "ask_json", boom)
    mails = [{"key": "b", "from": "x", "subject": "s", "date": "2026-11-18", "body": "b"}]
    assert gmail.classify(mails, {}) == [] and mails[0]["_failed"]
    gmail._unsee(mails)
    seen = _json.loads(gmail.SEEN.read_text())
    assert seen["ids"] == ["a", "c"] and seen["last"] == "2026-11-10"


def test_role_stem_merges_city_copies():
    stem = main.role_stem
    assert stem("Alternance Développeur Web Full stack - Attichy (F/H) (Apprentissage)") == stem("Alternance Développeur Web Full stack - Lille (H/F)")
    assert stem("Junior Data Analyst (m/f/d)") == "junior data analyst"
    assert stem("Data Analyst") != stem("Data Engineer")


def test_thin_caps_repeats_but_keeps_best_and_distinct_roles():
    cfg = {"max_per_company": {"default": 10, "Alt": 2}}
    alt = {f"a{i}": {"title": f"Alternance Développeur - City{i} (F/H)", "company": ["ISCOD", "Iscod Alternance"][i % 2],
                     "location": f"City{i}, France", "url": f"https://x.test/{i}", "source": "Board",
                     "category": "Alt", "check": {"chance": 50 + i}} for i in range(6)}
    alt["d1"] = {"title": "Alternance Data Analyst", "company": "iSCOD", "category": "Alt", "check": {"chance": 40}}
    alt["d2"] = {"title": "Alternance Cybersécurité", "company": "ISCOD", "category": "Alt", "check": {"chance": 30}}
    real = {f"r{i}": {"title": t, "company": "ASML", "category": "Jobs", "check": {"chance": 70}}
            for i, t in enumerate(["Data Science Intern", "ML Engineer Intern", "Customer Success Engineer"])}
    cur = {"c1": {"title": "Same Title", "company": "", "category": "Alt", "source": "Curated (web research)"}}
    listings = {**alt, **real, **cur}
    removed = main.thin(listings, cfg)
    kept_alt = [k for k in listings if k.startswith(("a", "d"))]
    assert kept_alt == ["a5", "d1"] or sorted(kept_alt) == ["a5", "d1"]   # best copy of the role + next best role, cap 2
    assert all(f"r{i}" in listings for i in range(3)) and "c1" in listings
    assert removed == 6
    assert [a["url"] for a in listings["a5"]["also"]] == [f"https://x.test/{i}" for i in (4, 3, 2, 1, 0)]   # links kept


def test_thin_never_merges_different_jobs_with_the_same_title_start():
    long = lambda what: f"You will handle {what} for our customers. " * 30
    j = lambda t, d="", loc="Remote": {"title": t, "company": "Acme", "category": "Jobs", "kind": "job", "location": loc,
                                       "description": d, "desc_from": "employer" if d else "", "check": {"chance": 60}, "url": t}
    listings = {"p": j("Support Engineer - Payments"), "i": j("Support Engineer - Identity"),
                "a": j("Data Analyst (Fraud)", long("fraud reviews")), "b": j("Data Analyst (Marketing)", long("campaign reports")),
                "r": j("QA Engineer - Remote"), "s": j("QA Engineer"),
                "x": j("Ops Analyst - Team A", long("payment disputes")), "y": j("Ops Analyst - Team B", long("payment disputes"))}
    assert main.thin(listings, {}) == 2
    assert {"p", "i", "a", "b"} <= set(listings) and len({"r", "s"} & set(listings)) == 1 and len({"x", "y"} & set(listings)) == 1


def test_new_categories_follow_the_chatgpt_plan(cfg):
    def job(title, desc):
        return make_job(id=title, title=title, location="Remote (worldwide)", work_mode="remote",
                        description=desc + " Fully remote, work from anywhere. English.")
    out = {j.title: j.category for j in match.score_jobs([
        job("Fraud Operations Analyst", "Transaction monitoring, chargebacks and KYC checks for a payments company."),
        job("Technical Support Engineer", "Troubleshoot API integrations for our SaaS platform customers."),
        job("AI Evaluator (French)", "Evaluate and rate LLM responses, paid hourly contract."),
        job("Junior Data Analyst", "SQL, Python and dashboards for our product team."),
        job("Ingénieur Hydraulique", "Conception de réseaux hydrauliques."),
    ], CV, cfg)}
    assert out["Fraud Operations Analyst"].startswith("💳"), out
    assert out["Technical Support Engineer"].startswith("🛠️"), out
    assert out["AI Evaluator (French)"].startswith(("💵", "🤖")), out
    assert out["Junior Data Analyst"].startswith("📊"), out
    assert "Ingénieur Hydraulique" not in out


def test_priority_and_hard_rules():
    from agent import screen
    good = {"keep": True, "chance": 80, "hire": 70, "career": 80, "geo": "worldwide", "currency": "USD",
            "schedule": "flexible", "employer": "foreign", "v": screen.VERSION}
    assert screen.priority(good) == 25 + 20 + 16 + 7 + 8 + 10 + 5
    unclear = {**good, "geo": "unverified", "currency": "unverified", "schedule": "night"}
    assert screen.priority(unclear) < screen.priority(good)
    assert screen.passes(good)
    for bad in ({"geo": "rejected"}, {"currency": "TND"}, {"employer": "tunisian"}, {"chance": 20}, {"keep": False}):
        assert not screen.passes({**good, **bad}), bad
    assert screen.passes({**good, "geo": "rejected", "v": 2})   # old verdicts wait for a re-screen


def test_two_cv_versions():
    from agent import tailor
    assert "FINTECH" in tailor.cv_version("💳 Fintech, payments & risk ops")
    assert "FINTECH" in tailor.cv_version("🛠️ Technical & product support")
    assert "AI & DATA" in tailor.cv_version("🤖 AI, LLM & AI operations")
    assert "AI & DATA" in tailor.cv_version("📊 Data & analytics")


def test_remjobs_parses_rows(monkeypatch):
    rows = [{"id": 123, "title": "Technical Support Specialist", "company": {"slug": "acme", "name": "Acme"},
             "regions": ["worldwide"], "seniority": "entry", "posted": 20000}]
    monkeypatch.setattr(sources, "_get", lambda *a, **k: {"rows": rows})
    jobs = sources.remjobs([], {"pages": 1, "roles": ["support"], "seniority": ["entry"]})
    assert jobs and jobs[0].company == "Acme" and "123" in jobs[0].url and jobs[0].work_mode == "remote"


def test_keejob_parses_the_offer_list_and_details(monkeypatch):
    lst = ("# Keejob\n- [Ingénieur IA](https://www.keejob.com/offres-emploi/1/ingenieur-ia.md): ECG · Tunis, Tunisie · CDI · Hybride · publiée le 2026-11-20\n"
           "- [Technicien Maintenance](https://www.keejob.com/offres-emploi/2/tech.md): X · Sousse · CDI · Sur site · publiée le 2026-11-20\n")
    md = ("# Ingénieur IA\n- **Lieu** : Tunis, Tunisie\n- **Type de contrat** : CDI\n- **Mode de travail** : Hybride\n"
          "- **Date de publication** : 2026-11-20\n- **Date d'expiration** : 2026-12-20\n## Description\nPython et LLM.")
    class R:
        def __init__(self, t):
            self.text = t
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    monkeypatch.setattr(sources, "http_get", lambda url, **kw: R(lst if url.endswith("llms-full.txt") else md))
    out = sources.keejob(None, {})
    assert [j.title for j in out] == ["Ingénieur IA"]                      # maintenance title never opened
    j = out[0]
    assert j.work_mode == "hybrid" and j.company == "ECG" and j.url.endswith("/1/ingenieur-ia/")
    assert "Application deadline: 2026-12-20" in j.description
