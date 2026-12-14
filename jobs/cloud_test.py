"""
Injury test: what does ESPN's injury feed actually look like?
Prints its structure, a few raw rows, status counts, and the injuries for the
teams playing in tonight's US games.
"""
import json
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
ET = ZoneInfo("America/New_York")


def get_json(url):
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.json()


def tonight_team_names():
    day = datetime.now(ET).date()
    data = get_json(f"{SITE}/scoreboard?dates={day:%Y%m%d}")
    names = set()
    for ev in data.get("events", []):
        for c in ev["competitions"][0]["competitors"]:
            names.add(c["team"]["displayName"])
    return day, names


def main():
    data = get_json(f"{SITE}/injuries")
    teams = data.get("injuries", [])
    print("Top-level keys:", list(data.keys()))
    print("Teams:", len(teams))
    print("Team entry keys:", list(teams[0].keys()))
    first = teams[0]["injuries"][0]
    print("Injury entry keys:", list(first.keys()))
    print("Raw sample:", json.dumps(first)[:700])

    rows = []
    for t in teams:
        team = t.get("displayName", "?")
        for inj in t.get("injuries", []):
            athlete = inj.get("athlete") or {}
            details = inj.get("details") or {}
            rows.append(
                {
                    "team": team,
                    "player": athlete.get("displayName", "?"),
                    "status": inj.get("status", "?"),
                    "type": details.get("type", ""),
                    "return": details.get("returnDate", ""),
                    "note": (inj.get("shortComment") or "")[:80],
                    "date": str(inj.get("date", ""))[:16],
                }
            )

    print("\nStatus counts:", dict(Counter(r["status"] for r in rows)))

    day, names = tonight_team_names()
    print(f"\nTonight's US slate ({day}): {len(names)} teams")
    tonight = [r for r in rows if r["team"] in names]
    print(f"Injury entries for those teams: {len(tonight)}\n")
    for r in tonight[:40]:
        print(f"{r['team'][:14]} | {r['player']} | {r['status']} | {r['type']} | {r['date']}")
        if r["note"]:
            print(f"    {r['note']}")


if __name__ == "__main__":
    main()
    
