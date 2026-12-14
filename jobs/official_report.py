"""
Official NBA injury report: find the newest PDF, read it, parse it.

The PDF text comes out with the spaces squeezed together and with reasons that
wrap onto lines above and below the player row, for example:

    Injury/Illness-LeftHamstringInjury      <- start of Brown's reason
    Brown,Jaylen Out
    Management                              <- end of Brown's reason

So the parser works line by line, carries the date, time, matchup and team
forward, attaches a reason's first line to the NEXT player row, and attaches
any non-first line to the PREVIOUS player row.
"""
import io
import re
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pdfplumber
import requests

ET = ZoneInfo("America/New_York")
BASE = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{d}_{t}.pdf"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}
HOURS_BACK = 30

TEAM_NAMES = [
    "AtlantaHawks", "BostonCeltics", "BrooklynNets", "CharlotteHornets",
    "ChicagoBulls", "ClevelandCavaliers", "DallasMavericks", "DenverNuggets",
    "DetroitPistons", "GoldenStateWarriors", "HoustonRockets", "IndianaPacers",
    "LAClippers", "LosAngelesClippers", "LosAngelesLakers", "MemphisGrizzlies",
    "MiamiHeat", "MilwaukeeBucks", "MinnesotaTimberwolves", "NewOrleansPelicans",
    "NewYorkKnicks", "OklahomaCityThunder", "OrlandoMagic", "Philadelphia76ers",
    "PhoenixSuns", "PortlandTrailBlazers", "SacramentoKings", "SanAntonioSpurs",
    "TorontoRaptors", "UtahJazz", "WashingtonWizards",
]
REASON_STARTS = (
    "injury/illness", "gleague", "notwithteam", "personal", "rest",
    "suspension", "trade", "coach", "healthandsafety", "return", "concussion",
)
DATE_RE = re.compile(r"^(\d{2}/\d{2}/\d{4})\s*")
TIME_RE = re.compile(r"^(\d{1,2}:\d{2})\s*\(ET\)\s*")
MATCHUP_RE = re.compile(r"^([A-Z]{2,3}@[A-Z]{2,3})\s*")
PLAYER_RE = re.compile(
    r"^(?P<name>[^,]+,\S+)\s+(?P<status>Out|Available|Questionable|Doubtful|Probable)"
    r"(?:\s+(?P<reason>.*))?$"
)


# ---------- finding and reading the PDF ----------

def slots():
    """15-minute slots in US Eastern time, newest first."""
    now = datetime.now(ET)
    t = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
    end = t - timedelta(hours=HOURS_BACK)
    while t >= end:
        yield t
        t -= timedelta(minutes=15)


def url_for(t):
    return BASE.format(d=t.strftime("%Y-%m-%d"), t=t.strftime("%I_%M%p"))


def find_latest():
    tried = 0
    for t in slots():
        tried += 1
        r = requests.get(url_for(t), headers=HEADERS, timeout=15)
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            return t, url_for(t), r.content, tried
    return None, None, None, tried


def pdf_lines(content):
    lines = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        for page in pdf.pages:
            lines.extend((page.extract_text() or "").splitlines())
    return lines


# ---------- parsing ----------

def split_team(text):
    squeezed = text.replace(" ", "")
    for name in TEAM_NAMES:
        if squeezed.startswith(name):
            count = i = 0
            while count < len(name):
                if text[i] != " ":
                    count += 1
                i += 1
            return name, text[i:].lstrip()
    return None, text


def pretty_team(name):
    name = re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", name)
    return name


def pretty_name(raw):
    last, first = raw.split(",", 1)
    last = re.sub(r"(?<=[a-z])(Jr\.|Sr\.|II|III|IV)$", r" \1", last)
    return f"{first} {last}".strip()


def pretty_reason(text):
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text or "")
    text = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", text)
    return text.strip()


def is_reason_start(line):
    return line.replace(" ", "").lower().startswith(REASON_STARTS)


def is_skippable(line):
    squeezed = line.replace(" ", "")
    return (
        not squeezed
        or squeezed.startswith("InjuryReport:")
        or squeezed.startswith("GameDateGameTime")
        or re.match(r"^Page\d+of\d+$", squeezed)
    )


def parse_report(lines):
    """Returns (rows, not_submitted_teams, unparsed_lines)."""
    rows, unparsed = [], []
    not_submitted = []
    game_date = game_time = matchup = team = None
    pending_reason = None
    last_row = None

    for raw in lines:
        line = raw.strip()
        if is_skippable(line):
            continue

        m = DATE_RE.match(line)
        if m:
            game_date, line = m.group(1), line[m.end():]
        m = TIME_RE.match(line)
        if m:
            game_time, line = m.group(1), line[m.end():]
        m = MATCHUP_RE.match(line)
        if m:
            matchup, line = m.group(1), line[m.end():]
        found_team, line = split_team(line)
        if found_team:
            # A reason's first line can sit just above the first player row of
            # a team, so do not clear pending_reason here.
            team = pretty_team(found_team)

        if line.replace(" ", "").upper().startswith("NOTYETSUBMITTED"):
            not_submitted.append(
                {
                    "team": team,
                    "game_date": game_date,
                    "game_time": game_time,
                    "matchup": matchup,
                }
            )
            last_row = None
            continue

        m = PLAYER_RE.match(line)
        if m:
            reason = m.group("reason") or ""
            if not reason and pending_reason:
                reason = pending_reason
            pending_reason = None
            last_row = {
                "game_date": game_date,
                "game_time": game_time,
                "matchup": matchup,
                "team": team,
                "player": pretty_name(m.group("name")),
                "status": m.group("status"),
                "reason": reason,
            }
            rows.append(last_row)
            continue

        if line and is_reason_start(line):
            pending_reason = line if not pending_reason else pending_reason + " " + line
            continue
        if line and last_row is not None:
            last_row["reason"] = (last_row["reason"] + " " + line).strip()
            continue
        if line:
            unparsed.append(raw)

    for row in rows:
        row["reason"] = pretty_reason(row["reason"])
    return rows, not_submitted, unparsed


# ---------- dry run (prints only, saves nothing) ----------

def dry_run():
    t, url, content, tried = find_latest()
    print(f"Slots tried: {tried}")
    if not content:
        print(f"No report found in the last {HOURS_BACK} hours.")
        return
    age = (datetime.now(ET) - t).total_seconds() / 3600
    print(f"Newest report: {t:%Y-%m-%d %I:%M %p} ET ({age:.1f} h old)")

    lines = pdf_lines(content)
    rows, not_submitted, unparsed = parse_report(lines)
    print(f"Text lines: {len(lines)} | player rows parsed: {len(rows)}")
    print("Status counts:", dict(Counter(r["status"] for r in rows)))
    names = ", ".join(str(n["team"]) for n in not_submitted)
    print(f"Teams NOT YET SUBMITTED ({len(not_submitted)}): {names}")

    print("\n--- Rows for Bulls, Heat, Hawks, Suns ---")
    for r in rows:
        if any(k in (r["team"] or "") for k in ("Bulls", "Heat", "Hawks", "Suns")):
            print(f"{r['game_date']} {r['matchup']} | {r['team']} | {r['player']} | {r['status']} | {r['reason'][:60]}")

    print(f"\n--- Lines the parser could not place: {len(unparsed)} ---")
    for line in unparsed[:25]:
        print(line[:110])


if __name__ == "__main__":
    dry_run()
