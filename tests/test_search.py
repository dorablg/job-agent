"""Flous v2 phase 2: the Search page's engine."""
import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agent import dashboard, opportunity, search

PAGE = ("Deep Learning Indaba 2027 travel grants. The Indaba is open to applicants from all African countries. "
        "Travel grants cover flights and accommodation for selected students. There is no registration fee. "
        "Apply by 15 March 2027.")


def test_quotes_must_really_be_on_the_page():
    assert search.on_page("open to applicants from all African countries", PAGE)
    assert search.on_page("Open to applicants from ALL African countries!", PAGE)      # punctuation / case
    assert not search.on_page("open to applicants from every country in the world", PAGE)
    assert not search.on_page("open", PAGE)                                              # too short to prove anything


def test_record_drops_invented_quotes():
    ai = {"relevant": True, "score": 88, "title": "Deep Learning Indaba 2027", "organiser": "Deep Learning Indaba",
          "type": "conference", "deadline": "2027-03-15", "location": "Kigali, Rwanda", "tunisia": "yes",
          "tunisia_quote": "The Indaba is open to applicants from all African countries.",
          "funding": {"travel": {"status": "covered", "quote": "Travel grants cover flights and accommodation for selected students."},
                      "stipend": {"status": "covered", "quote": "Each student receives 500 dollars."}},   # not on the page
          "fee_quote": "", "apply_url": "https://deeplearningindaba.com/apply", "summary": "x"}
    r = search.record(ai, {"url": "https://blog.example/indaba", "text": PAGE, "via": "web"})
    assert r["ai_elig"]["tunisia"] == "yes"
    assert "travel" in r["ai_funding"] and "stipend" not in r["ai_funding"]
    assert r["url"] == "https://deeplearningindaba.com/apply" and r["via"] == "https://blog.example/indaba"
    assert r["type"] == "conference" and r["kind"] == "event" and r["deadline"] == "2027-03-15"
    # invented eligibility -> stays unknown
    fake = search.record({**ai, "tunisia_quote": "Tunisians are especially welcome."}, {"url": "u", "text": PAGE})
    assert fake["ai_elig"] is None


def test_ai_reading_fills_what_rules_cannot_but_never_overrides_a_no():
    r = search.record({"relevant": True, "type": "conference", "tunisia": "yes",
                       "tunisia_quote": "The Indaba is open to applicants from all African countries.",
                       "funding": {"accommodation": {"status": "covered", "quote": "Travel grants cover flights and accommodation for selected students."}}},
                      {"url": "https://x.org", "text": PAGE})
    out = opportunity.apply(r, "2026-12-06")
    assert out["elig"]["tunisia"] == "yes" and out["funding"]["accommodation"]["status"] == "covered"
    closed = opportunity.apply({**r, "description": PAGE + " This call is only open to EU citizens."}, "2026-12-06")
    assert closed["verdict"] == "rejected"


def test_request_is_encrypted_like_the_dashboard_does(monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-password-123")
    key = search.search_key()
    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, b"paid AI conferences 2027", None)
    code = base64.b64encode(json.dumps({"iv": base64.b64encode(iv).decode(), "ct": base64.b64encode(ct).decode()}).encode()).decode()
    assert search.decode_request(code) == "paid AI conferences 2027"
    assert search.decode_request("work in Bali") == "work in Bali"            # typed by hand on GitHub
    assert key != search.search_key("another-password")


def test_official_link_from_an_opportunity_blog():
    html = ('<p>Share on <a href="https://facebook.com/sharer?u=x">Facebook</a></p>'
            '<p><a href="/category/fellowships">Fellowships</a></p>'
            '<p>For more information, <a href="https://fellowship.example.org/call">visit the official website</a>.</p>')
    assert search.official_link("https://opportunitydesk.org/2026/12/x/", html) == "https://fellowship.example.org/call"
    assert search.official_link("https://opportunitydesk.org/x", "<p>no links</p>") == ""


def test_run_without_web_key_uses_trusted_sites(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(search.llm, "available", lambda: True)
    monkeypatch.setattr(search, "plan", lambda q, today: {"type": "conference", "title": "AI conferences", "web_queries": [q],
                                                           "site_keywords": ["AI conference"], "must": "travel paid"})
    monkeypatch.setattr(search, "opportunity_sites", lambda kw, sites: [
        {"url": "https://opportunitydesk.org/indaba", "title": "Indaba", "html": "<p>" + PAGE + "</p>" * 3 + "x" * 400, "via": "opportunitydesk.org"}])
    monkeypatch.setattr(search, "fetch", lambda url: ("", ""))
    calls = []

    def fake_ask(prompt, **kw):
        calls.append(prompt)
        return {"results": [{"i": 0, "relevant": True, "score": 90, "title": "Deep Learning Indaba 2027", "type": "conference",
                             "tunisia": "yes", "tunisia_quote": "The Indaba is open to applicants from all African countries."}]}
    monkeypatch.setattr(search.llm, "ask_json", fake_ask)
    s = search.run("paid AI conferences", cfg={"opportunity_search": {"sites": ["https://opportunitydesk.org"]}}, today="2026-12-06")
    assert len(s["results"]) == 1 and s["results"][0]["search"] == s["id"] and s["web"] is False
    assert "paid AI conferences" in calls[0]


def test_searches_store_roundtrip_and_board_merge(tmp_path, monkeypatch):
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-password-123")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    f = tmp_path / "searches.enc"
    rows = [{"id": "q-1", "q": "x", "results": [{"id": "s-1", "title": "A"}, {"id": "on-board", "title": "B"}]}]
    dashboard.save_searches(rows, f)
    assert dashboard.load_searches(f) == rows
    assert [r["id"] for r in dashboard.search_rows(rows, {"on-board": {}})] == ["s-1"]


def test_short_funding_items_need_a_covered_sentence_before_them():
    page = "All expenses are covered for participants: International travel costs, Accommodation, Visa cost. Travel tips below."
    assert search.on_page_item("Accommodation", page)
    assert not search.on_page_item("Accommodation", "Accommodation is up to you. Nothing is paid.")


def test_instant_search_may_only_reach_the_configured_sites():
    html = dashboard.with_csp('<meta content="__CSP__"><script>1</script>',
                              ["https://opportunitydesk.org", "https://evil.example/path?x", "http://plain.example"])
    assert "https://opportunitydesk.org" in html and "https://api.tavily.com" in html and "https://remotive.com" in html
    assert "evil.example" not in html and "plain.example" not in html
