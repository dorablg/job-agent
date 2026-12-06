"""Flous v2 phase 3: scheduled discovery and category scoring."""
import yaml

from agent import discover, opportunity
from agent.main import ROOT

STANDING = [{"id": "a", "every_days": 2}, {"id": "b", "every_days": 3}, {"id": "c", "every_days": 7}]


def test_due_by_schedule_longest_waiting_first():
    entries = {"auto-a": {"at": "2026-12-05T06:00"}, "auto-b": {"at": "2026-12-01T06:00"}, "auto-c": {"at": "2026-12-04T06:00"}}
    assert [s["id"] for s in discover.due(STANDING, entries, "2026-12-06", 5)] == ["b"]
    assert [s["id"] for s in discover.due(STANDING, {}, "2026-12-06", 2)] == ["a", "b"]          # never run: due now
    assert [s["id"] for s in discover.due(STANDING, entries, "2026-12-11", 1)] == ["b"]


def test_merge_keeps_open_results_and_reports_only_new_ones():
    old = {"id": "auto-a", "at": "2026-12-01", "first": "2026-11-01", "results": [
        {"id": "s-old", "found": "2026-11-02", "deadline": "2027-01-10"},
        {"id": "s-closed", "found": "2026-10-01", "deadline": "2026-11-01"},      # closed > 2 weeks ago: dropped
        {"id": "s-again", "found": "2026-11-05", "title": "old title"}]}
    new = {"id": "auto-a", "at": "2026-12-06", "results": [{"id": "s-again", "found": "2026-12-06", "title": "new title"},
                                                           {"id": "s-new", "found": "2026-12-06"}]}
    entry, fresh = discover.merge(old, new, "2026-12-06")
    ids = [r["id"] for r in entry["results"]]
    assert set(ids) == {"s-old", "s-again", "s-new"} and [r["id"] for r in fresh] == ["s-new"]
    again = next(r for r in entry["results"] if r["id"] == "s-again")
    assert again["found"] == "2026-11-05" and again["title"] == "new title"     # first-seen date kept, content refreshed
    assert entry["auto"] and entry["first"] == "2026-11-01" and all(r["search"] == "auto-a" for r in entry["results"])


def test_priority_rewards_what_is_really_paid_and_eligibility():
    base = {"title": "X Fellowship", "kind": "fellowship", "type": "fellowship", "score": 80, "url": "u",
            "deadline": "2027-01-10"}
    full = opportunity.apply({**base, "description": "Open to all nationalities. The fellowship covers travel and "
                              "accommodation. A monthly stipend is paid to fellows. Tuition is waived for all fellows."}, "2026-12-06")
    vague = opportunity.apply({**base, "description": "A great fully funded fellowship for young people."}, "2026-12-06")
    assert full["priority"] > vague["priority"] + 20
    closed = opportunity.apply({**base, "description": "Only open to US citizens. Stipend paid."}, "2026-12-06")
    assert closed["priority"] == 0


def test_jobs_keep_the_ai_check_priority():
    r = opportunity.apply({"title": "Support Engineer", "kind": "job", "url": "u", "check": {"priority": 77}}, "2026-12-06")
    assert "priority" not in r or r["priority"] == 77


def test_standing_searches_in_config_are_complete():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    ss = cfg["standing_searches"]
    assert {s["type"] for s in ss} == {"fellowship", "scholarship", "conference", "mobility"}
    for s in ss:
        assert s["type"] in opportunity.TYPES and s["site_keywords"] and s["web_queries"] and s["must"] and s["every_days"] >= 1
    assert len({s["id"] for s in ss}) == len(ss)
