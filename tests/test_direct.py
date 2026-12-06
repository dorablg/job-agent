"""RemJobs hides apply links behind a paywall: the agent links the employer's own posting instead."""
from agent import direct


def test_titles_match_despite_punctuation():
    assert direct.same_title("Technical Support Specialist – SaaS", "Technical Support Specialist - SaaS")
    assert not direct.same_title("Senior Backend Engineer", "Junior Frontend Engineer")
    assert not direct.same_title("Junior Logistics Analyst", "Senior Logistics Analyst")


def test_finds_the_job_on_the_employers_board(monkeypatch):
    boards = {("lever", "peoplegrove"): (("Technical Support Specialist – SaaS", "https://jobs.lever.co/peoplegrove/1"),)}
    monkeypatch.setattr(direct, "board", lambda ats, tok: boards.get((ats, tok), ()))
    monkeypatch.setattr(direct, "employer_site", lambda d: ((), (), ""))
    assert direct.find("Technical Support Specialist - SaaS", "PeopleGrove", "peoplegrove") == \
        ("https://jobs.lever.co/peoplegrove/1", "direct")


def test_falls_back_to_careers_page_then_search_never_remjobs(monkeypatch):
    monkeypatch.setattr(direct, "board", lambda ats, tok: ())
    monkeypatch.setattr(direct, "remjobs_company", lambda name: {})
    monkeypatch.setattr(direct, "employer_site", lambda d: ((), (), f"https://{d}/careers"))
    assert direct.find("QA Engineer", "i4DM", "i4dm", "i4dm.com") == ("https://i4dm.com/careers", "careers")
    rows = [{"title": "QA Engineer", "company": "Acme", "url": "https://www.remjobs.works/job/acme/qa-engineer-500a2e0d39928618"},
            {"title": "Other", "company": "B", "url": "https://jobs.lever.co/b/1"}]
    direct.resolve(rows, today="2026-12-06", workers=1)
    assert "google.com/search" in rows[0]["url"] and rows[0]["link_how"] == "search"
    assert rows[0]["via"].startswith("https://www.remjobs.works/") and "via" not in rows[1]


def test_unresolved_links_are_retried_after_a_few_days(monkeypatch):
    calls = []
    monkeypatch.setattr(direct, "find", lambda *a: calls.append(a) or ("https://jobs.ashbyhq.com/acme/1", "direct"))
    monkeypatch.setattr(direct, "remjobs_company", lambda name: {})
    row = {"title": "QA", "company": "Acme", "url": "https://www.google.com/search?q=x", "link_how": "search",
           "via": "https://www.remjobs.works/job/acme/qa-500a2e0d39928618", "link_checked": "2026-12-05"}
    assert direct.resolve([row], today="2026-12-06") == 0 and not calls          # checked yesterday: wait
    assert direct.resolve([row], today="2026-12-09") == 1 and row["link_how"] == "direct"
