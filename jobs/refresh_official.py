"""
Official NBA injury report job: saves the newest report into Supabase.

A team marked "NOT YET SUBMITTED" is saved too, because for those teams a
missing player does NOT mean the player is healthy.
"""
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone

import requests

from daily_history import SB_HEADERS, SB_URL, finish_run, now_iso, sb_upsert
from official_report import ET, find_latest, parse_report, pdf_lines

MAX_REPORT_AGE_HOURS = 12


def norm(text):
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z]", "", text.lower())


def iso_date(us_date):
    return datetime.strptime(us_date, "%m/%d/%Y").date().isoformat()


def build_official_rows(rows, not_submitted, player_ids, report_time, run_ts, fallback_date):
    out = {}
    for r in rows:
        day = iso_date(r["game_date"]) if r["game_date"] else fallback_date
        key = f"{day}|{norm(r['team'])}|{norm(r['player'])}"
        out[key] = {
            "row_key": key,
            "report_time": report_time,
            "game_date": day,
            "game_time": r["game_time"],
            "matchup": r["matchup"],
            "team_name": r["team"],
            "player_name": r["player"],
            "player_id": player_ids.get(norm(r["player"])),
            "status": r["status"],
            "reason": r["reason"],
            "fetched_at": run_ts,
        }
    for n in not_submitted:
        day = iso_date(n["game_date"]) if n["game_date"] else fallback_date
        key = f"{day}|{norm(n['team'])}|TEAM"
        out[key] = {
            "row_key": key,
            "report_time": report_time,
            "game_date": day,
            "game_time": n["game_time"],
            "matchup": n["matchup"],
            "team_name": n["team"],
            "player_name": None,
            "player_id": None,
            "status": "Not yet submitted",
            "reason": None,
            "fetched_at": run_ts,
        }
    return list(out.values())


def load_player_ids():
    r = requests.get(
        f"{SB_URL}/rest/v1/players",
        params={"select": "espn_id,name", "limit": "5000"},
        headers=SB_HEADERS,
        timeout=30,
    )
    r.raise_for_status()
    return {norm(p["name"]): p["espn_id"] for p in r.json()}


def start_run():
    r = requests.post(
        f"{SB_URL}/rest/v1/job_runs",
        headers={**SB_HEADERS, "Prefer": "return=representation"},
        json={"job_name": "refresh_official"},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()[0]["id"]


def run():
    t, url, content, tried = find_latest()
    if not content:
        raise RuntimeError("No official injury report found in the last 30 hours")
    age_hours = (datetime.now(ET) - t).total_seconds() / 3600
    if age_hours > MAX_REPORT_AGE_HOURS:
        raise RuntimeError(f"Newest official report is {age_hours:.0f} hours old")

    rows, not_submitted, unparsed = parse_report(pdf_lines(content))
    if len(rows) + len(not_submitted) < 5:
        raise RuntimeError("Official report parsed to almost nothing; its format may have changed")

    ids = load_player_ids()
    report_time = t.astimezone(timezone.utc).isoformat()
    out = build_official_rows(
        rows, not_submitted, ids, report_time, now_iso(), t.date().isoformat()
    )
    sb_upsert("official_injuries", out, "row_key")

    matched = sum(1 for r in rows if ids.get(norm(r["player"])))
    note = (
        f"Report {t:%Y-%m-%d %H:%M} ET: {len(rows)} players "
        f"{dict(Counter(r['status'] for r in rows))}, "
        f"{len(not_submitted)} teams not yet submitted, "
        f"{matched}/{len(rows)} players matched to ESPN ids."
    )
    if len(unparsed) > 5:
        raise RuntimeError(note + f" {len(unparsed)} lines not placed, first: {unparsed[:3]}")
    if unparsed:
        note += f" {len(unparsed)} lines not placed."
    return note


def main():
    run_id = start_run()
    try:
        note = run()
        finish_run(run_id, True, note)
        print(note)
    except Exception as e:
        finish_run(run_id, False, f"{type(e).__name__}: {e}")
        raise


if __name__ == "__main__":
    main()
