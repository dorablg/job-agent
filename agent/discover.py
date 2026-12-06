"""Scheduled discovery (Flous v2, phase 3): the standing searches in config.yaml run by themselves, a couple per day,
for fellowships, master's scholarships, conferences and mobility. Same engine as the Search page.

Each standing search keeps ONE entry on the Search page ("Watching"). Every run adds what is new, keeps what is
still open, and drops results whose deadline passed more than two weeks ago. New VERIFIED results go to Telegram.

  python -m agent.discover            # the due searches (the "discover" workflow, daily)
  python -m agent.discover masters-ai # one search now, due or not
"""
from __future__ import annotations

import os
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import yaml

from . import enrich, opportunity, profile, resume, search

ROOT = Path(__file__).resolve().parent.parent
KEEP_RESULTS = 60


def due(standing: list[dict], entries: dict[str, dict], today: str, limit: int) -> list[dict]:
    """Searches whose turn has come, longest-waiting first."""
    def last(s):
        return (entries.get("auto-" + s["id"]) or {}).get("at", "")[:10]
    todo = [s for s in standing
            if not last(s) or (date.fromisoformat(today) - date.fromisoformat(last(s))).days >= s.get("every_days", 3)]
    return sorted(todo, key=last)[:limit]


def merge(old: dict | None, new: dict, today: str) -> tuple[dict, list[dict]]:
    """One entry per standing search: old results that are still open + new ones. Returns (entry, newly found)."""
    cutoff = (date.fromisoformat(today) - timedelta(days=14)).isoformat()
    prev = {r["id"]: r for r in (old or {}).get("results", [])}
    fresh = [r for r in new["results"] if r["id"] not in prev]
    results = {**prev}
    for r in new["results"]:   # a re-read keeps its first-seen date
        results[r["id"]] = {**r, "found": prev.get(r["id"], r).get("found", r.get("found"))}
    keep = [r for r in results.values() if not (r.get("deadline") and r["deadline"] < cutoff)]
    keep.sort(key=lambda r: r.get("found", ""), reverse=True)
    entry = {**new, "results": keep[:KEEP_RESULTS], "auto": True, "first": (old or {}).get("first", new["at"])}
    for r in entry["results"]:
        r["search"] = entry["id"]
    return entry, fresh


def run_one(s: dict, cfg: dict, entries: dict, today: str) -> tuple[dict, list[dict]]:
    fixed = {k: s[k] for k in ("type", "title", "must", "site_keywords", "web_queries") if k in s}
    got = search.run(s["title"], cfg, today, fixed_plan=fixed)
    got["id"] = "auto-" + s["id"]
    entry, fresh = merge(entries.get(got["id"]), got, today)
    return entry, fresh


def verified(rows: list[dict], today: str) -> list[dict]:
    return [r for r in (opportunity.apply(enrich.apply(dict(r)), today) for r in rows) if r["verdict"] == "verified"]


def main() -> None:
    from . import dashboard, gmail, telegram
    from .main import load_env
    from .match import find_cv, load_cv
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    load_env()
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    profile.for_ai()
    today = datetime.now(UTC).date().isoformat()
    standing = cfg.get("standing_searches", [])
    searches = dashboard.load_searches()
    entries = {x["id"]: x for x in searches}
    only = sys.argv[1:]
    todo = [s for s in standing if s["id"] in only] if only else due(standing, entries, today, cfg.get("discovery_per_run", 2))
    if not todo:
        print("No standing search is due today")
        return
    news = []
    for s in todo:
        print(f"== {s['id']} ({s['type']})")
        try:
            entry, fresh = run_one(s, cfg, entries, today)
        except Exception as ex:   # one broken search never stops the others
            print(f"  failed: {ex}")
            continue
        entries[entry["id"]] = entry
        good = verified(fresh, today)
        news += good
        print(f"  {len(entry['results'])} results kept, {len(fresh)} new, {len(good)} new verified")
    order = [x["id"] for x in searches]
    searches = [entries[i] for i in order if i in entries] + [e for i, e in entries.items() if i not in order]
    dashboard.save_searches(searches)
    if dashboard.enabled():
        out = dashboard.build(dashboard.load(), (resume.text() or load_cv(find_cv(ROOT / "cv"))), cfg, gmail.load_responses(), searches)
        print(f"Dashboard rebuilt -> {out}")
    if news and telegram.configured():
        url = os.getenv("DASHBOARD_URL", "")
        icon = {t: label.split()[0] for t, label in opportunity.TYPES.items()}
        news.sort(key=lambda r: r.get("priority", 0), reverse=True)
        lines = [f"{icon.get(r['type'], '•')} {r['title']}" + (f" (deadline {r['deadline']})" if r.get("deadline") else "")
                 for r in news[:8]]
        telegram.try_send_text("🧭 New verified opportunities:\n" + "\n".join(lines),
                               url=(url + "#search") if url else None, button="🧭 Open in Flous")


if __name__ == "__main__":
    main()
