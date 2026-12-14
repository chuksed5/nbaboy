"""
Injury refresh job.
Reads ESPN's injury feed and saves one row per injury into Supabase.

Important: ESPN's "status" field is only Out or Day-To-Day and can be old.
The comment text usually holds the real label (questionable, doubtful,
probable...), so the label is read from the comment first.
"""
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests

from daily_history import (
    ET,
    SB_HEADERS,
    SB_URL,
    SITE,
    espn_get,
    finish_run,
    game_status,
    now_iso,
    parse_utc,
    sb_upsert,
)

WEEKDAY_PATTERN = r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"

# Checked in this order; the first match wins.
RULES = [
    ("doubtful", ["doubtful"]),
    ("questionable", ["questionable", "game-time decision", "game time decision"]),
    ("probable", ["probable"]),
    (
        "out",
        [
            "ruled out", "listed as out", "is out", "are out", "will be out",
            "won't play", "will not play", "will miss", "inactive list",
            "out for", "out indefinitely",
        ],
    ),
    (
        "available",
        [
            "is available", "available for", "will play", "cleared to play",
            "expected to play", "upgraded to available",
        ],
    ),
]


def classify(short_comment, status):
    text = (short_comment or "").lower().replace("\u2019", "'")
    for label, words in RULES:
        if any(w in text for w in words):
            return label
    # No clear wording in the comment: fall back to ESPN's coarse status.
    return "out" if status == "Out" else "day_to_day"


def player_id_from(athlete):
    for link in athlete.get("links", []) or []:
        match = re.search(r"/player/_/id/(\d+)", link.get("href", ""))
        if match:
            return int(match.group(1))
    return int(athlete["id"]) if str(athlete.get("id", "")).isdigit() else None


def next_game_days():
    """Team name -> weekday (US Eastern) of its next unfinished game."""
    today = datetime.now(ET).date()
    best = {}
    for day in (today, today + timedelta(days=1)):
        data = espn_get(f"{SITE}/scoreboard?dates={day:%Y%m%d}")
        for ev in data.get("events", []):
            if game_status(ev) == "final":
                continue
            start = parse_utc(ev["date"])
            for c in ev["competitions"][0]["competitors"]:
                name = c["team"]["displayName"]
                if name not in best or start < best[name][0]:
                    best[name] = (start, start.astimezone(ET).strftime("%A"))
    return {name: value[1] for name, value in best.items()}


def applies_to_game(comment, next_day):
    """True/False if the comment names a weekday; None if it names none."""
    if not next_day:
        return None
    days = set(re.findall(WEEKDAY_PATTERN, (comment or "").lower()))
    if not days:
        return None
    return next_day.lower() in days


def build_rows(data, run_ts, next_days=None):
    next_days = next_days or {}
    rows = {}
    for team in data.get("injuries", []):
        team_name = team.get("displayName")
        for inj in team.get("injuries", []):
            athlete = inj.get("athlete") or {}
            name = athlete.get("displayName") or "?"
            details = inj.get("details") or {}
            key = str(inj.get("id") or f"{team_name}-{name}")
            reported = inj.get("date")
            next_day = next_days.get(team_name)
            rows[key] = {
                "espn_injury_id": key,
                "player_id": player_id_from(athlete),
                "player_name": name,
                "team_name": team_name,
                "team_abbr": None,
                "status": inj.get("status"),
                "injury_type": details.get("type"),
                "short_comment": (inj.get("shortComment") or "")[:300],
                "detail": (inj.get("longComment") or "")[:600],
                "availability": classify(inj.get("shortComment"), inj.get("status")),
                "reported_at": parse_utc(reported).isoformat() if reported else None,
                "next_game_day": next_day,
                "applies_to_next_game": applies_to_game(inj.get("shortComment"), next_day),
                "source": "espn",
                "fetched_at": run_ts,
            }
    return rows


def start_run():
    r = requests.post(
        f"{SB_URL}/rest/v1/job_runs",
        headers={**SB_HEADERS, "Prefer": "return=representation"},
        json={"job_name": "refresh_injuries"},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()[0]["id"]


def run():
    data = espn_get(f"{SITE}/injuries")
    try:
        next_days = next_game_days()
        day_note = ""
    except Exception as e:
        next_days = {}
        day_note = f" Next-game check unavailable ({type(e).__name__})."
    rows = build_rows(data, now_iso(), next_days)
    if len(rows) < 20:
        raise RuntimeError(f"Injury feed looks empty or changed: {len(rows)} rows")
    newest = max(r["reported_at"] for r in rows.values() if r["reported_at"])
    if parse_utc(newest) < datetime.now(timezone.utc) - timedelta(hours=48):
        raise RuntimeError(f"Injury feed looks stale, newest update: {newest}")
    sb_upsert("injuries", list(rows.values()), "espn_injury_id")
    counts = dict(Counter(r["availability"] for r in rows.values()))
    other_day = sum(1 for r in rows.values() if r["applies_to_next_game"] is False)
    return (
        f"{len(rows)} injuries saved. {counts}. Newest update: {newest}. "
        f"{other_day} notes are about a different game day.{day_note}"
    )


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
