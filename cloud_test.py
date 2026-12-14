"""
Step 1 test: can a cloud server reach the NBA data sources?
Prints OK or FAIL for each source, with the time it took.
"""
import time

import requests

TRAE_YOUNG_ID = 1629027
SEASON = "2026-27"
INJURY_PDF = (
    "https://ak-static.cms.nba.com/referee/injury/"
    "Injury-Report_2026-12-11_08_00PM.pdf"
)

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


def live_scoreboard():
    from nba_api.live.nba.endpoints import scoreboard

    data = scoreboard.ScoreBoard(timeout=20).get_dict()
    return f"{len(data['scoreboard']['games'])} games on the board"


def schedule_json():
    url = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"
    r = requests.get(url, timeout=20)
    r.raise_for_status()
    dates = r.json()["leagueSchedule"]["gameDates"]
    return f"{len(dates)} game dates in the schedule"


def player_game_log():
    from nba_api.stats.endpoints import playergamelog

    log = playergamelog.PlayerGameLog(
        player_id=TRAE_YOUNG_ID, season=SEASON, timeout=20
    )
    rows = log.get_data_frames()[0]
    return f"{len(rows)} games found for the test player"


def injury_report_pdf():
    r = requests.get(INJURY_PDF, timeout=20)
    r.raise_for_status()
    return f"PDF downloaded, {len(r.content)} bytes"


check("Live scoreboard (nba_api.live)", live_scoreboard)
check("Schedule JSON (cdn.nba.com)", schedule_json)
check("Player game log (stats.nba.com)", player_game_log)
check("Official injury report PDF", injury_report_pdf)

print("\nSUMMARY")
for name, ok in results.items():
    print(("PASS  " if ok else "BLOCKED  ") + name)
