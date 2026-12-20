"""Full job descriptions, scoring from the living profile, balanced ranking, and "verified" only from the employer."""
import json
import re
from pathlib import Path

from agent import dashboard, describe, main, opportunity, screen

ROOT = Path(__file__).resolve().parent.parent
LONG = "About the role. You will help customers. Requirements: 1 year of experience with SQL. " * 12


class Resp:
    def __init__(self, text="", status=200, url="https://x.test/job", data=None):
        self.text, self.status_code, self.url, self.ok, self._d = text, status, url, status < 400, data

    def json(self):
        return self._d


def row(**kw):
    return {"id": "a", "title": "Support Engineer", "company": "Acme", "kind": "job", "source": "RemJobs", "link_how": "direct",
            "url": "https://boards.greenhouse.io/acme/jobs/12", "description": "Support Engineer at Acme.", "location": "Worldwide",
            "mode": "remote", **kw}


def test_reads_the_employers_posting(monkeypatch):
    monkeypatch.setattr(describe, "_get", lambda url, **k: Resp(data={"content": LONG, "location": {"name": "France Remote"}}))
    r = row()
    assert describe.is_thin(r) and describe.fill([r], today="2026-12-20") == [r]
    assert r["desc_from"] == "employer" and r["employer_location"] == "France Remote" and "1 year of experience" in r["description"]
    assert not describe.is_thin(r) and describe.fill([r], today="2026-12-30") == []


def test_page_data_wrong_page_and_closed_jobs(monkeypatch):
    ld = json.dumps({"@type": "JobPosting", "description": LONG, "applicantLocationRequirements": {"name": "US"}})
    text, where = describe.from_html(f'<script type="application/ld+json">{ld}</script>')
    assert len(text) > 500 and where == "US"
    other = ld.replace('"@type"', '"title": "Data Privacy & Contracts Counsel", "@type"')
    assert describe.from_html(f'<script type="application/ld+json">{other}</script>', "Applied AI Engineer")[0] == describe.WRONG
    assert describe.from_html(f"<body>{LONG}</body>", "Some Other Job") == ("", "")          # not this job's page
    monkeypatch.setattr(describe, "_get", lambda url, **k: Resp(status=410))
    r = row(url="https://acme.applytojob.com/apply/x/y")
    assert describe.fill([r], today="2026-12-20") == [] and r["closed"] is True
    for url in ("https://www.google.com/search?q=x", "https://www.remjobs.works/job/a/b"):    # never a search page
        assert not describe.readable(row(url=url))


def test_unreadable_pages_wait_before_a_retry(monkeypatch):
    calls = []
    monkeypatch.setattr(describe, "fetch", lambda u, t="": calls.append(u) or ("", ""))
    r = row()
    describe.fill([r], today="2026-12-20")
    describe.fill([r], today="2026-12-21")
    assert len(calls) == 1 and "desc_from" not in r
    describe.fill([r], today="2026-12-26")
    assert len(calls) == 2


def test_a_short_posting_is_a_real_posting(monkeypatch):
    short = "Answer customers by chat and email. French and English needed. Remote from any country, part-time."
    auto = ("Support Engineer at Acme. Remote, open to people in Tunisia (RemJobs: worldwide). Seniority: entry. "
            "Type: full-time. Team: customer-support. Skills: 1, 4.")
    assert describe.is_thin(row(description="")) and describe.is_thin(row()) and describe.is_thin(row(description=auto))
    assert not describe.is_thin(row(description=short)) and "TITLE ONLY" not in screen._item(row(description=short))
    c = {"priority": 80, "family": "qa"}
    a, b = (dashboard.ranked([opportunity.apply(row(check=dict(c), description=d))])[0] for d in (short, short + " " + LONG))
    assert not a["thin"] and a["bal"] == b["bal"]      # same job, same rank, whatever the length
    monkeypatch.setattr(describe, "_get", lambda url, **k: Resp(data={"content": short, "location": {"name": "Remote"}}))
    r = row(description=auto)
    assert describe.fill([r], today="2026-12-20") == [r] and short in r["description"] and r["desc_from"] == "employer"


def test_digest_keeps_what_comes_late():
    text = "We are a nice company. " * 100 + "You must be based in Germany. Minimum 5 years of experience required."
    d = screen.digest(text)
    assert len(d) <= 1800 and "based in Germany" in d and "5 years" in d
    assert "TITLE ONLY" in screen._item(row()) and "employer page: US" in screen._item(row(employer_location="US"))


def test_no_profile_copy_in_the_code_and_no_profile_means_no_screening(monkeypatch):
    assert not hasattr(screen, "PROFILE")
    monkeypatch.setattr(screen.llm, "available", lambda: True)
    monkeypatch.setattr(screen.profile, "for_screening", lambda p=None: "")
    assert screen.screen([{"id": "a", "title": "x"}]) == {}


def test_screening_profile_has_confirmed_facts_only():
    p = {"identity": {"base": "Sousse"}, "facts": [{"text": "Has a BSc", "confirmed": True}, {"text": "Won a prize", "confirmed": False}],
         "pending": [{"text": "Secret pending"}]}
    t = screen.profile.for_screening(p)
    assert "Has a BSc" in t and "prize" not in t and "pending" not in t


def test_outdated_verdicts():
    assert screen.outdated({"v": 3}) and screen.outdated({"v": screen.VERSION, "pv": "old"}, "new")
    assert not screen.outdated({"v": screen.VERSION, "pv": "new"}, "new") and not screen.outdated({"v": screen.VERSION}, "")


def test_one_company_cannot_fill_the_top():
    rows = [("Alignerr", "ai_training", 90)] * 20 + [("Wise", "fintech_ops", 80), ("Aircall", "tech_support", 78)]
    b = screen.balance(rows)
    top = sorted(range(len(rows)), key=lambda i: -b[i])[:5]
    assert 20 in top and 21 in top and top[0] == 0
    assert screen.balance([]) == []


def test_verified_needs_the_employers_own_words():
    label = opportunity.apply(row())
    assert label["verdict"] == "check" and label["elig"]["source"] == "job site label"
    us = opportunity.apply(row(desc_from="employer", employer_location="US", description=LONG))
    assert us["verdict"] == "check" and "US" in us["elig"]["quote"]
    said = opportunity.apply(row(desc_from="employer", description=LONG + " This role is open to candidates from any location."))
    assert said["verdict"] == "verified" and "any location" in said["elig"]["quote"]
    about = opportunity.apply(row(desc_from="employer", description=LONG + " Our product serves customers worldwide every day."))
    assert about["verdict"] == "check"
    story = opportunity.apply(row(desc_from="employer", description=LONG + " Growing up in Tunisia, our founders met at school."))
    assert story["verdict"] == "check"
    own = opportunity.apply(row(source="Binance careers", location="Africa, Remote", description=LONG))
    assert own["verdict"] == "verified"


def test_full_text_survives_the_next_run():
    old = {"a": {**row(desc_from="employer", description=LONG), "found": "2026-12-01"}}
    dashboard.upsert(old, row(found="2026-12-20"))
    assert old["a"]["description"] == LONG and old["a"]["desc_from"] == "employer"


def test_ranked_marks_title_only_and_lowers_it():
    c = {"priority": 80, "family": "qa"}
    rows = [opportunity.apply(row(id="t", company="A", check=dict(c))),
            opportunity.apply(row(id="f", company="B", check=dict(c), desc_from="employer", description=LONG + " We hire worldwide."))]
    t, f = dashboard.ranked(rows)
    assert t["thin"] and not f["thin"] and f["bal"] > t["bal"]


def test_her_2027_role_order_sets_the_head_start(cfg):
    c = lambda f: {"priority": 70, "family": f}
    a, b = dashboard.ranked([opportunity.apply(row(id="f", company="A", check=c("fintech_ops"))),
                             opportunity.apply(row(id="d", company="B", check=c("data")))], cfg.get("family_bonus"))
    fb = cfg["family_bonus"]
    assert a["bal"] - b["bal"] == fb["fintech_ops"] - fb["data"]
    assert fb["fintech_ops"] > fb["ai_training"] > fb["tech_support"] > fb["data"] > fb["research"] > fb["qa"] > fb["customer_success"]


def test_matches_are_judged_again_on_the_full_posting(monkeypatch, cfg):
    from tests.conftest import make_job
    jobs = [make_job(id="x", url="https://jobs.lever.co/a/1", source="RemJobs", work_mode="remote", location="Worldwide"),
            make_job(id="y", url="https://jobs.lever.co/a/2", source="RemJobs", work_mode="remote", location="Worldwide")]
    monkeypatch.setattr(describe, "fetch", lambda u, t="": (LONG, "US") if u.endswith("1") else (describe.GONE, ""))
    monkeypatch.setattr(main, "score_jobs", lambda js, *a: js)
    monkeypatch.setattr(main.screen, "screen", lambda rows: {r["id"]: {"keep": False, "chance": 10, "v": 4} for r in rows})
    kept, dropped = main.read_full_postings(jobs, "cv", cfg)
    assert kept == [] and {j.id for j in dropped} == {"x", "y"}


def test_agents_hold_forms_with_sensitive_answers():
    js = (ROOT / "extension" / "content.js").read_text(encoding="utf-8")
    rx = re.compile(re.search(r"MUST_CHECK = /(.*)/i;", js).group(1), re.I)
    for q in ("Are you legally authorized to work in the United States?", "Will you now or in the future require sponsorship?",
              "How many years of SQL experience do you have?", "Do you need a work permit?", "Years of experience"):
        assert rx.search(q), q
    for q in ("First name", "Why do you want to work here?", "LinkedIn profile", "Tell us about a project"):
        assert not rx.search(q), q
    assert "fill.confirm.length" in (ROOT / "extension" / "background.js").read_text(encoding="utf-8")


def test_jobs_abroad_are_kept_worldwide_but_not_on_site_in_tunisia(cfg):
    from agent import enrich, match
    from tests.conftest import make_job
    offer = " We offer visa sponsorship and a relocation package for the right candidate."
    body = "You will build machine learning models in Python with our data team. Junior friendly." * 3
    jobs = [make_job(id="r", title="Machine Learning Engineer", location="Berlin, Germany", work_mode="onsite", description=body + offer),
            make_job(id="n", title="Machine Learning Engineer", location="Berlin, Germany", work_mode="onsite", description=body),
            make_job(id="i", title="Machine Learning Summer Intern", location="Amsterdam", work_mode="onsite", kind="internship",
                     description=body + offer),
            make_job(id="t", title="Machine Learning Engineer", location="Tunis, Tunisia", work_mode="onsite", description=body + offer)]
    got = {j.id: j.category for j in match.score_jobs(jobs, "Python machine learning data", cfg)}
    assert got == {"r": "✈️ Jobs abroad & relocation", "n": "✈️ Jobs abroad & relocation",
                   "i": "🎓 Internships in AI, data & software"}
    assert enrich.relocation("job", "onsite", "London", "We cannot offer visa sponsorship. Relocation package.") == ""
    rec = opportunity.apply(enrich.apply({"id": "r", "title": "ML Engineer", "kind": "job", "mode": "onsite", "location": "Berlin",
                                          "source": "Lever", "description": body + offer, "url": "https://x.test"}))
    assert rec["elig"]["tunisia"] == "relocation" and "visa sponsorship" in rec["elig"]["quote"] and rec["verdict"] == "verified"
