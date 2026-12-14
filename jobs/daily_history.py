"""
Daily history job (runs once a day at 09:00 WAT).

Saves tonight's US slate, the rosters of the teams playing, and each
player's finished games into Supabase.

Safety rules:
  - If any game is still in progress, it saves the slate and stops.
  - Preseason games are ignored.
  - Any failure is written to job_runs and the job fails loudly.
"""
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

ET = ZoneInfo("America/New_York")
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
WEB = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}
PAUSE = 0.3  # seconds between ESPN requests, to keep the load light
SB_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SB_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
SB_HEADERS = {
    "apikey": SB_KEY,
    "Authorization": f"Bearer {SB_KEY}",
    "Content-Type": "application/json",
}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ---------- small helpers ----------

def parse_utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def et_date(text):
    """US Eastern game day for an ESPN timestamp."""
    return parse_utc(text).astimezone(ET).date().isoformat()


def to_num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def game_status(event):
    kind = event["status"]["type"]
    if kind.get("completed"):
        return "final"
    if kind.get("state") == "in":
        return "in_progress"
    return "scheduled"


def espn_get(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


# ---------- Supabase ----------

def sb_upsert(table, rows, on_conflict):
    for i in range(0, len(rows), 500):
        r = requests.post(
            f"{SB_URL}/rest/v1/{table}",
            params={"on_conflict": on_conflict},
            headers={**SB_HEADERS, "Prefer": "resolution=merge-duplicates,return=minimal"},
            json=rows[i : i + 500],
            timeout=30,
        )
        if not r.ok:
            raise RuntimeError(f"Supabase {table}: {r.status_code} {r.text[:300]}")


def start_run():
    r = requests.post(
        f"{SB_URL}/rest/v1/job_runs",
        headers={**SB_HEADERS, "Prefer": "return=representation"},
        json={"job_name": "daily_history"},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()[0]["id"]


def finish_run(run_id, ok, note):
    requests.patch(
        f"{SB_URL}/rest/v1/job_runs",
        params={"id": f"eq.{run_id}"},
        headers=SB_HEADERS,
        json={"finished_at": now_iso(), "ok": ok, "note": note[:500]},
        timeout=30,
    )


# ---------- ESPN loaders ----------

def load_slate():
    """Games for yesterday and today (US Eastern). Returns (rows, scheduled_team_ids)."""
    today = datetime.now(ET).date()
    games, scheduled_teams = {}, {}
    for day in (today - timedelta(days=1), today):
        data = espn_get(f"{SITE}/scoreboard?dates={day:%Y%m%d}")
        time.sleep(PAUSE)
        for ev in data.get("events", []):
            comp = ev["competitions"][0]
            home = away = None
            ids = {}
            for c in comp["competitors"]:
                team = c["team"]
                ids[str(team["id"])] = team["abbreviation"]
                if c["homeAway"] == "home":
                    home = team["abbreviation"]
                else:
                    away = team["abbreviation"]
            status = game_status(ev)
            games[ev["id"]] = {
                "espn_event_id": ev["id"],
                "game_date": et_date(ev["date"]),
                "start_time": parse_utc(ev["date"]).isoformat(),
                "home_abbr": home,
                "away_abbr": away,
                "status": status,
                "updated_at": now_iso(),
            }
            if status == "scheduled":
                scheduled_teams.update(ids)
    return list(games.values()), scheduled_teams


def load_roster(team_id, abbr):
    data = espn_get(f"{SITE}/teams/{team_id}/roster")
    flat = []
    for item in data.get("athletes", []):
        flat.extend(item["items"] if "items" in item else [item])
    players = []
    for a in flat:
        if "id" not in a:
            continue
        players.append(
            {
                "espn_id": int(a["id"]),
                "name": a.get("displayName") or a.get("fullName") or "?",
                "team_abbr": abbr,
                "position": (a.get("position") or {}).get("abbreviation"),
                "updated_at": now_iso(),
            }
        )
    return players


def load_player_games(player_id):
    data = espn_get(f"{WEB}/athletes/{player_id}/gamelog")
    labels = data.get("labels", [])
    if not labels:
        return []  # no games yet
    idx = {name: i for i, name in enumerate(labels)}
    for needed in ("MIN", "PTS", "REB", "AST"):
        if needed not in idx:
            raise RuntimeError(f"ESPN game log format changed, labels: {labels}")
    meta = data.get("events", {})
    rows = {}
    for season_type in data.get("seasonTypes", []):
        if "preseason" in str(season_type.get("displayName", "")).lower():
            continue
        for category in season_type.get("categories", []):
            for ev in category.get("events", []):
                event_id = str(ev.get("eventId"))
                info = meta.get(event_id)
                stats = ev.get("stats", [])
                if not info or len(stats) <= max(idx.values()):
                    continue
                minutes = to_num(stats[idx["MIN"]])
                points = to_num(stats[idx["PTS"]])
                rebounds = to_num(stats[idx["REB"]])
                assists = to_num(stats[idx["AST"]])
                if None in (minutes, points, rebounds, assists):
                    continue  # did not play
                rows[event_id] = {
                    "player_id": player_id,
                    "event_id": event_id,
                    "game_date": et_date(info["gameDate"]),
                    "opponent": (info.get("opponent") or {}).get("abbreviation"),
                    "minutes": minutes,
                    "points": int(round(points)),
                    "rebounds": int(round(rebounds)),
                    "assists": int(round(assists)),
                }
    return list(rows.values())


# ---------- main flow ----------

def run():
    games, scheduled_teams = load_slate()
    sb_upsert("games", games, "espn_event_id")

    if any(g["status"] == "in_progress" for g in games):
        return f"Saved {len(games)} games. Skipped player history: games in progress."
    if not scheduled_teams:
        return f"Saved {len(games)} games. No upcoming games, nothing to refresh."

    player_count = game_rows = 0
    errors = []
    for team_id, abbr in scheduled_teams.items():
        roster = load_roster(team_id, abbr)
        time.sleep(PAUSE)
        sb_upsert("players", roster, "espn_id")
        for player in roster:
            try:
                rows = load_player_games(player["espn_id"])
                sb_upsert("player_games", rows, "player_id,event_id")
                game_rows += len(rows)
            except Exception as e:
                errors.append(f"{player['name']}: {type(e).__name__}: {str(e)[:80]}")
            player_count += 1
            time.sleep(PAUSE)

    note = (
        f"{len(games)} games, {len(scheduled_teams)} teams, "
        f"{player_count} players, {game_rows} player-games, {len(errors)} errors."
    )
    if errors:
        note += " First errors: " + " | ".join(errors[:3])
        if len(errors) > max(3, player_count // 10):
            raise RuntimeError(note)
    return note


def main():
    if not SB_URL or not SB_KEY:
        raise SystemExit("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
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
