"""
Test 3: can ESPN's public JSON replace stats.nba.com from a cloud server?
Prints a player's last 10 games, plus injuries, dated scoreboard and roster.
"""
import time

import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}
TRAE_ESPN_ID = 4277905
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
WEB = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba"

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


def get_json(url):
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.json()


def gamelog_last_10():
    data = get_json(f"{WEB}/athletes/{TRAE_ESPN_ID}/gamelog")
    labels = data["labels"]
    meta = data.get("events", {})
    rows = []
    for season_type in data.get("seasonTypes", []):
        for category in season_type.get("categories", []):
            for ev in category.get("events", []):
                stats = dict(zip(labels, ev["stats"]))
                info = meta.get(str(ev["eventId"]), {})
                rows.append(
                    (
                        str(info.get("gameDate", "?"))[:10],
                        info.get("opponent", {}).get("abbreviation", "?"),
                        stats.get("MIN"),
                        stats.get("PTS"),
                    )
                )
    rows.sort(reverse=True)
    print("   Date        Opp  MIN  PTS")
    for date, opp, mins, pts in rows[:10]:
        print(f"   {date}  {opp:<4} {mins:<4} {pts}")
    return f"{len(rows)} games parsed, labels: {', '.join(labels[:8])}"


def injuries():
    data = get_json(f"{SITE}/injuries")
    teams = data.get("injuries", [])
    total = sum(len(t.get("injuries", [])) for t in teams)
    return f"{len(teams)} teams, {total} injury entries"


def scoreboard_for_date():
    data = get_json(f"{SITE}/scoreboard?dates=20261213")
    return f"{len(data.get('events', []))} games on 2026-12-13"


def team_roster():
    data = get_json(f"{SITE}/teams/1/roster")
    return f"{len(data.get('athletes', []))} players listed"


check("ESPN player game log, last 10", gamelog_last_10)
check("ESPN injuries", injuries)
check("ESPN scoreboard by date", scoreboard_for_date)
check("ESPN team roster", team_roster)

print("\nSUMMARY")
for name, ok in results.items():
    print(("PASS  " if ok else "BLOCKED  ") + name)
        
