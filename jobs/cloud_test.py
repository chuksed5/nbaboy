"""
Test 2: find NBA data sources that a cloud server can reach.
Prints OK or FAIL for each source, with the time it took.
"""
import time

import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
}
TRAE_NBA_ID = 1629027
TRAE_ESPN_ID = 4277905
SEASON = "2026-27"
# Game number 100 of the 2026-27 season; it should be a finished game.
PAST_GAME_ID = "0022600100"

results = {}


def check(name, fn):
    start = time.time()
    try:
        detail = fn()
        print(f"[OK]   {name} ({time.time() - start:.1f}s): {detail}")
        results[name] = True
    except Exception as e:
        print(f"[FAIL] {name} ({time.time() - start:.1f}s): {type(e).__name__}: {str(e)[:200]}")
        results[name] = False


def get_json(url, timeout=20):
    r = requests.get(url, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    return r.json()


def schedule_with_headers():
    data = get_json(
        "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"
    )
    return f"{len(data['leagueSchedule']['gameDates'])} game dates"


def past_boxscore():
    data = get_json(
        f"https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{PAST_GAME_ID}.json"
    )
    game = data["game"]
    home = game["homeTeam"]
    players = len(home.get("players", []))
    return f"{home['teamName']} box score, {players} players, status: {game['gameStatusText']}"


def espn_scoreboard():
    data = get_json(
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
    )
    return f"{len(data.get('events', []))} events"


def espn_gamelog():
    data = get_json(
        "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/"
        f"athletes/{TRAE_ESPN_ID}/gamelog"
    )
    return f"keys: {', '.join(list(data.keys())[:6])}"


def stats_gamelog_with_headers():
    from nba_api.stats.endpoints import playergamelog

    log = playergamelog.PlayerGameLog(
        player_id=TRAE_NBA_ID, season=SEASON, headers=HEADERS, timeout=15
    )
    return f"{len(log.get_data_frames()[0])} games found"


check("Schedule JSON with headers (cdn.nba.com)", schedule_with_headers)
check("Past game box score (cdn.nba.com live data)", past_boxscore)
check("ESPN scoreboard", espn_scoreboard)
check("ESPN player game log", espn_gamelog)
check("stats.nba.com game log with headers", stats_gamelog_with_headers)

print("\nSUMMARY")
for name, ok in results.items():
    print(("PASS  " if ok else "BLOCKED  ") + name)
    
