"""Flous v2 phase 1: one opportunity model for every type, with evidence, and the living profile."""
from agent import opportunity as op
from agent import profile


def rec(**kw):
    r = {"id": "x", "title": "", "company": "", "url": "https://example.org/p", "location": "", "description": "",
         "kind": "job", "category": ""}
    r.update(kw)
    return r


def test_types():
    assert op.opp_type(rec(title="Customer Support Specialist")) == "job"
    assert op.opp_type(rec(title="Erasmus Mundus Scholarship 2027 in AI", kind="fellowship")) == "scholarship"
    assert op.opp_type(rec(title="Tor Community Fellowship 2027", kind="fellowship")) == "fellowship"
    assert op.opp_type(rec(title="Deep Learning Indaba 2027 travel grants", kind="event")) == "conference"
    assert op.opp_type(rec(title="Working Holiday visa programme")) == "mobility"
    assert op.opp_type(rec(title="MSc Data Science", category="🎓 Study + work programs", kind="fellowship")) == "scholarship"
    assert op.opp_type(rec(title="Data Analyst", type="conference")) == "conference"      # explicit type wins
    assert op.opp_type(rec(title="Scholarship Program Analyst")) == "job"                  # a job about scholarships


def test_eligibility_needs_a_sentence():
    yes = op.apply(rec(title="Support Engineer", location="Remote", description="We hire worldwide. Apply now please."))
    assert yes["elig"]["tunisia"] == "yes" and "worldwide" in yes["elig"]["quote"] and yes["verdict"] == "verified"
    # the AI said worldwide, but nothing on the page says so: still to check, never a silent YES
    ai_only = op.apply(rec(title="Support Engineer", check={"geo": "worldwide", "why": "remote"}))
    assert ai_only["elig"]["tunisia"] == "unknown" and ai_only["verdict"] == "check"
    no = op.apply(rec(title="Support Engineer", description="This role is only open to US citizens. Thanks a lot."))
    assert no["elig"]["tunisia"] == "no" and no["verdict"] == "rejected"


def test_region_list_without_tunisia_is_not_a_yes():
    r = op.apply(rec(title="Tor Community Fellowship", kind="fellowship",
                     description="Middle East and North Africa: Palestine, Syria. Stipend available for fellows."))
    assert r["elig"]["tunisia"] == "unknown"
    r = op.apply(rec(title="VLIR-UOS Scholarship", kind="fellowship",
                     description="Open to students from 25 developing countries in Africa and Asia only."))
    assert r["elig"]["tunisia"] == "unknown"
    r = op.apply(rec(title="ARUA Fellowship", kind="fellowship", description="Applicants must be African nationals with a PhD."))
    assert r["elig"]["tunisia"] == "yes"


def test_programme_abroad_is_not_rejected_for_its_location():
    r = op.apply(rec(title="MSc Data Science with Placement Year", kind="fellowship", location="Coventry, United Kingdom",
                     category="🎓 Study + work programs", tunisia="no", check={"geo": "rejected", "why": "on-site UK"}))
    assert r["type"] == "scholarship" and r["elig"]["tunisia"] == "unknown" and r["verdict"] == "check"


def test_pay_to_apply_and_expired_are_rejected():
    fee = op.apply(rec(title="Swedish Scholarship", kind="fellowship",
                       description="Open to all nationalities. Pay the application fee of SEK 900 to apply."))
    assert fee["verdict"] == "rejected" and "pay" in fee["verdict_why"].lower() and fee["fees"]
    free = op.apply(rec(title="Summer School", kind="event", description="There is no application fee. Open to all nationalities."))
    assert free["fees"] == ""
    old = op.apply(rec(title="Fellowship", kind="fellowship", deadline="2026-01-01"), today="2026-12-06")
    assert old["verdict"] == "rejected" and "Deadline" in old["verdict_why"]


def test_funding_is_broken_down_with_quotes():
    r = op.apply(rec(title="Erasmus Mundus Scholarship", kind="fellowship", deadline="2027-01-15",
                     description="Open to all nationalities. The scholarship covers tuition fees in full. "
                                 "A monthly allowance of EUR 1,400 is paid. Travel costs are covered up to EUR 3,000."))
    f = r["funding"]
    assert f["tuition"]["status"] == "covered" and "tuition" in f["tuition"]["quote"]
    assert f["stipend"]["status"] == "covered"
    assert f["travel"]["status"] == "partial"
    assert f["accommodation"]["status"] == "unknown"
    assert any(e["field"] == "tuition" for e in r["evidence"])
    # "fully funded" alone is only a claim, never a confirmed breakdown
    claim = op.apply(rec(title="Fully Funded Fellowship", kind="fellowship", description="This is a fully funded programme for youth."))
    assert claim["funding"]["travel"]["status"] == "claimed" and claim["verdict"] == "check"


def test_migration_keeps_every_existing_field():
    old = rec(title="Billing Support", ai={"cover_letter": "x"}, check={"geo": "worldwide"}, link_how="direct", via="v")
    new = op.apply(dict(old))
    assert all(new[k] == v for k, v in old.items() if k != "type")
    assert {"type", "elig", "funding", "fees", "evidence", "verdict", "verdict_why"} <= set(new)


def test_statuses_map_from_the_dashboard():
    assert op.status("new") == "discovered" and op.status("applied") == "submitted" and op.status("queued") == "ready"
    assert op.status("skip") == "withdrawn" and op.status("") == "discovered"


PROFILE = {
    "identity": {"name": "D", "base": "Sousse", "citizenship": "Tunisian", "languages": "English"},
    "facts": [{"id": "a", "text": "BSc Computer Science", "confirmed": True},
              {"id": "b", "text": "Secret unconfirmed fact", "confirmed": False}],
    "achievements": [{"id": "x", "title": "Cases", "role": "Investigates", "result": "30% fewer errors", "confirmed": True},
                     {"id": "y", "title": "Made-up award", "confirmed": False}],
    "pending": [{"id": "w", "text": "Wave Research Fellowship", "source": "ChatGPT", "confirmed": False}],
}


def test_profile_only_uses_confirmed_items():
    t = profile.text(PROFILE)
    assert "BSc Computer Science" in t and "30% fewer errors" in t
    assert "Secret unconfirmed fact" not in t and "Made-up award" not in t and "Wave" not in t
    assert profile.pending(PROFILE) == [{"id": "w", "text": "Wave Research Fellowship", "source": "ChatGPT", "terms": []}]


def test_profile_version_changes_only_with_usable_content():
    v1 = profile.version(PROFILE)
    more_pending = {**PROFILE, "pending": PROFILE["pending"] + [{"id": "z", "text": "other", "confirmed": False}]}
    assert profile.version(more_pending) == v1
    changed = {**PROFILE, "facts": PROFILE["facts"] + [{"id": "c", "text": "IELTS 7", "confirmed": True}]}
    assert profile.version(changed) != v1 and len(v1) == 8


def test_profile_falls_back_to_profile_txt(tmp_path, monkeypatch):
    monkeypatch.setattr(profile, "FILE", tmp_path / "missing.yaml")
    old = tmp_path / "profile.txt"
    old.write_text("Old profile text", encoding="utf-8")
    monkeypatch.setattr(profile, "OLD_FILE", old)
    monkeypatch.setattr(profile, "load", lambda path=None: {})
    t, v = profile.for_ai()
    assert t == "Old profile text" and v and profile.current_version() == v
