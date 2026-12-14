"""
Official NBA injury report test.
Finds the newest report PDF, reads it, and prints how it is laid out
so the real parser can be written from what it actually looks like.
"""
import io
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
WATCH = ["Powell", "Miller", "Larsson", "Dort", "Haliburton", "Doncic", "Irving"]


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


def main():
    t, url, content, tried = find_latest()
    print(f"Slots tried: {tried}")
    if not content:
        print(f"No report found in the last {HOURS_BACK} hours.")
        return
    age = datetime.now(ET) - t
    print(f"Newest report: {t:%Y-%m-%d %I:%M %p} ET ({age.total_seconds() / 3600:.1f} h old)")
    print(url)
    print(f"Size: {len(content)} bytes")

    with pdfplumber.open(io.BytesIO(content)) as pdf:
        print(f"Pages: {len(pdf.pages)}")
        text = pdf.pages[0].extract_text() or ""
        lines = text.splitlines()
        print("\n--- First 30 text lines of page 1 ---")
        for line in lines[:30]:
            print(line[:110])

        tables = pdf.pages[0].extract_tables()
        print(f"\nTables found on page 1: {len(tables)}")
        if tables:
            print("First rows of the first table:")
            for row in tables[0][:6]:
                print(row)

        print("\n--- Lines mentioning players we are watching ---")
        found = 0
        for page in pdf.pages:
            for line in (page.extract_text() or "").splitlines():
                if any(name in line for name in WATCH):
                    print(line[:110])
                    found += 1
        if not found:
            print("(none of the watched names appear)")


if __name__ == "__main__":
    main()
            
