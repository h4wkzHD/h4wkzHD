#!/usr/bin/env python3
"""Generate an animated "nmap-style" scan of a GitHub contribution calendar.

Usage:
  GITHUB_TOKEN=... python3 activity_scan.py --user h4wkzHD --out dist
  python3 activity_scan.py --user h4wkzHD --out dist --demo   # fake data, no network
"""
import argparse
import datetime as dt
import json
import os
import random
import urllib.request
from xml.sax.saxutils import escape

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount contributionLevel weekday } }
      }
    }
  }
}
"""

LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}

THEMES = {
    "dark": dict(bg="#0d1117", text="#c9d1d9", dim="#6e7681", cmd="#f0f6fc", accent="#f85149",
                 empty="#161b22", flash="#ffffff",
                 levels=["#161b22", "#4a1517", "#7d1d20", "#b62324", "#f85149"]),
    "light": dict(bg="#ffffff", text="#1f2328", dim="#8c959f", cmd="#1f2328", accent="#cf222e",
                  empty="#ebedf0", flash="#1f2328",
                  levels=["#ebedf0", "#ffcecb", "#ff8182", "#cf222e", "#82071e"]),
}

FS = 14
CW = FS * 0.6
LH = 22
PAD_X = 24
CELL = 11
GAP = 3
STEP = CELL + GAP
W = 860
SCAN_DUR = 4.0
TYPE_SPEED = 0.055
PROMPT = "h4wkz@kali:~$ "
DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fetch(user, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": user}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "activity-scan"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    if "errors" in data:
        raise SystemExit(f"GraphQL error: {data['errors']}")
    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def fetch_public(user):
    """Read the public profile calendar (includes private contributions when the
    'Private contributions' profile setting is on). No token needed."""
    import re
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions",
                                 headers={"User-Agent": "Mozilla/5.0 activity-scan"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "replace")
    return parse_public(html)


def parse_public(html):
    import re
    attr = re.compile(r'([\w-]+)="([^"]*)"')
    cells = {}
    for tag in re.findall(r'<td\b[^>]*ContributionCalendar-day[^>]*>', html):
        a = dict(attr.findall(tag))
        if "data-date" in a:
            cells[a.get("id", "")] = {"date": a["data-date"], "level": int(a.get("data-level", 0) or 0)}
    counts = {}
    for tag_attrs, text in re.findall(r'<tool-tip\b([^>]*)>(.*?)</tool-tip>', html, re.S):
        target = dict(attr.findall(tag_attrs)).get("for")
        m = re.match(r'\s*([\d,]+)\s+contribution', text)
        counts[target] = int(m.group(1).replace(",", "")) if m else 0
    if not cells:
        raise ValueError("no calendar cells found")
    names = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
    days = sorted(
        ({"date": c["date"], "contributionCount": counts.get(cid, 0),
          "contributionLevel": names[min(c["level"], 4)],
          "weekday": (dt.date.fromisoformat(c["date"]).weekday() + 1) % 7}
         for cid, c in cells.items()),
        key=lambda d: d["date"])
    weeks, cur = [], []
    for d in days:
        if d["weekday"] == 0 and cur:
            weeks.append({"contributionDays": cur})
            cur = []
        cur.append(d)
    if cur:
        weeks.append({"contributionDays": cur})
    m = re.search(r'([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year', html)
    total = int(m.group(1).replace(",", "")) if m else sum(d["contributionCount"] for d in days)
    return {"totalContributions": total, "weeks": weeks}


def demo_calendar():
    random.seed(7)
    start = dt.date.today() - dt.timedelta(days=364)
    start -= dt.timedelta(days=(start.weekday() + 1) % 7)  # back to Sunday
    weeks, total, day = [], 0, start
    while day <= dt.date.today():
        week = []
        for _ in range(7):
            if day > dt.date.today():
                break
            n = random.choice([0] * 7 + [1, 2, 3, 5, 8])
            total += n
            lvl = "NONE" if n == 0 else ["FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"][min(3, n // 2)]
            week.append({"date": day.isoformat(), "contributionCount": n, "contributionLevel": lvl,
                         "weekday": (day.weekday() + 1) % 7})
            day += dt.timedelta(days=1)
        weeks.append({"contributionDays": week})
    return {"totalContributions": total, "weeks": weeks}


def stats(cal):
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    active = [d for d in days if d["contributionCount"] > 0]
    streak = best = 0
    for d in days:
        streak = streak + 1 if d["contributionCount"] > 0 else 0
        best = max(best, streak)
    per_wd = [0] * 7
    for d in days:
        per_wd[d["weekday"]] += d["contributionCount"]
    busiest = DAYS[per_wd.index(max(per_wd))] if any(per_wd) else "—"
    return dict(total=cal["totalContributions"], active=len(active), streak=best, busiest=busiest)


def prompt_text(x, y, t):
    return (f'<text x="{x}" y="{y}" xml:space="preserve">'
            f'<tspan fill="{t["accent"]}" font-weight="bold">h4wkz</tspan>'
            f'<tspan fill="{t["dim"]}">@</tspan><tspan fill="{t["text"]}">kali</tspan>'
            f'<tspan fill="{t["dim"]}">:~$ </tspan></text>')


def build(cal, user, theme, delay=0.0):
    t = THEMES[theme]
    s = stats(cal)
    out, defs = [], []
    y = 30
    time = 0.2 + delay

    # typed command
    cmd = f"nmap --scan-activity {user}"
    out.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{time:.2f}s" fill="freeze"/>'
               f'{prompt_text(PAD_X, y, t)}</g>')
    cx = PAD_X + len(PROMPT) * CW
    n = len(cmd)
    vals = ";".join(f"{i * CW:.1f}" for i in range(n + 1))
    dur = n * TYPE_SPEED
    defs.append(f'<clipPath id="type"><rect x="{cx:.1f}" y="{y - FS - 2}" width="0" height="{LH}">'
                f'<animate attributeName="width" values="{vals}" calcMode="discrete" '
                f'begin="{time + 0.25:.2f}s" dur="{dur:.2f}s" fill="freeze"/></rect></clipPath>')
    out.append(f'<text x="{cx:.1f}" y="{y}" fill="{t["cmd"]}" clip-path="url(#type)" '
               f'xml:space="preserve">{escape(cmd)}</text>')
    time += 0.25 + dur + 0.3
    y += LH

    def line(segs, at):
        spans = "".join(f'<tspan fill="{t[c]}">{escape(txt)}</tspan>' for c, txt in segs)
        return (f'<text x="{PAD_X}" y="{{y}}" opacity="0" xml:space="preserve">{spans}'
                f'<animate attributeName="opacity" from="0" to="1" begin="{at:.2f}s" dur="0.15s" fill="freeze"/></text>')

    out.append(line([("dim", f"Starting scan on github.com/{user} — last 365 days")], time).format(y=y))
    time += 0.4
    y += 18

    # grid
    weeks = cal["weeks"]
    gx0, gy0 = PAD_X, y + 14
    grid_w = len(weeks) * STEP
    grid = [f'<g opacity="0"><animate attributeName="opacity" from="0" to="1" begin="{time:.2f}s" dur="0.3s" fill="freeze"/>']
    last_month = None
    for wi, w in enumerate(weeks):
        days = w["contributionDays"]
        if days:
            m = int(days[0]["date"][5:7])
            if m != last_month and wi < len(weeks) - 2:
                grid.append(f'<text x="{gx0 + wi * STEP}" y="{gy0 - 5}" fill="{t["dim"]}" font-size="10">{MONTHS[m - 1]}</text>')
                last_month = m
    scan_start = time + 0.4
    for wi, w in enumerate(weeks):
        x = gx0 + wi * STEP
        hit = scan_start + SCAN_DUR * (wi * STEP + CELL / 2) / grid_w
        for d in w["contributionDays"]:
            yy = gy0 + d["weekday"] * STEP
            lvl = LEVELS.get(d["contributionLevel"], 0)
            if lvl == 0:
                grid.append(f'<rect x="{x}" y="{yy}" width="{CELL}" height="{CELL}" rx="2" fill="{t["empty"]}"/>')
            else:
                grid.append(
                    f'<rect x="{x}" y="{yy}" width="{CELL}" height="{CELL}" rx="2" fill="{t["empty"]}">'
                    f'<animate attributeName="fill" values="{t["flash"]};{t["levels"][lvl]}" '
                    f'begin="{hit:.2f}s" dur="0.45s" fill="freeze"/></rect>')
    grid.append('</g>')
    out.extend(grid)

    # scanner beam
    gh = 7 * STEP - GAP
    defs.append(f'<linearGradient id="trail" x1="0" y1="0" x2="1" y2="0">'
                f'<stop offset="0%" stop-color="{t["accent"]}" stop-opacity="0"/>'
                f'<stop offset="100%" stop-color="{t["accent"]}" stop-opacity="0.35"/></linearGradient>')
    out.append(
        f'<g opacity="0">'
        f'<set attributeName="opacity" to="1" begin="{scan_start:.2f}s"/>'
        f'<animate attributeName="opacity" from="1" to="0" begin="{scan_start + SCAN_DUR:.2f}s" dur="0.3s" fill="freeze"/>'
        f'<g><animateTransform attributeName="transform" type="translate" from="0 0" to="{grid_w} 0" '
        f'begin="{scan_start:.2f}s" dur="{SCAN_DUR}s" fill="freeze"/>'
        f'<rect x="{gx0 - 48}" y="{gy0 - 4}" width="48" height="{gh + 8}" fill="url(#trail)"/>'
        f'<rect x="{gx0 - 1}" y="{gy0 - 4}" width="2" height="{gh + 8}" fill="{t["accent"]}"/></g></g>')

    y = gy0 + gh + 30
    time = scan_start + SCAN_DUR + 0.4

    results = [
        [("accent", "[+] "), ("text", f"{s['total']} contributions found across {s['active']} active days")],
        [("accent", "[+] "), ("text", f"longest streak: {s['streak']} days · most active: {s['busiest']}")],
        [("dim", f"Nmap done: 1 host up, scanned in {SCAN_DUR + 0.02:.2f} seconds")],
    ]
    for segs in results:
        out.append(line(segs, time).format(y=y))
        y += LH
        time += 0.25

    y += 8
    out.append(f'<g opacity="0"><set attributeName="opacity" to="1" begin="{time:.2f}s" fill="freeze"/>'
               f'{prompt_text(PAD_X, y, t)}'
               f'<rect x="{PAD_X + len(PROMPT) * CW:.1f}" y="{y - FS + 1}" width="{CW:.1f}" height="{FS + 3}" fill="{t["accent"]}">'
               f'<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;0.5;0.5;1" dur="1s" repeatCount="indefinite"/>'
               f'</rect></g>')
    h = y + 20

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}">
<defs>{"".join(defs)}</defs>
<style>text{{font-family:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;font-size:{FS}px;}}</style>
<rect width="100%" height="100%" fill="{t["bg"]}"/>
{chr(10).join(out)}
</svg>
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--out", default="dist")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--delay", type=float, default=11.5, help="seconds to wait (lets the terminal finish first)")
    a = ap.parse_args()
    if a.demo:
        cal = demo_calendar()
    else:
        try:
            cal = fetch_public(a.user)
        except Exception as e:  # fall back to the GraphQL API
            print(f"public calendar unavailable ({e}), using API")
            cal = fetch(a.user, os.environ["GITHUB_TOKEN"])
    os.makedirs(a.out, exist_ok=True)
    for th in THEMES:
        with open(os.path.join(a.out, f"scan-{th}.svg"), "w", encoding="utf-8") as f:
            f.write(build(cal, a.user, th, a.delay))
    print(f"ok — {cal['totalContributions']} contributions")


if __name__ == "__main__":
    main()
