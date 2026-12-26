"""Draws stats-city.svg, stats-dials.svg and stats-scan.svg from live GitHub data.

Run by .github/workflows/stats.yml. Needs only Python 3 and a GITHUB_TOKEN.
"""
import datetime as dt
import json
import math
import os
import random
import urllib.request
from html import escape

USER = os.environ.get("GH_USER", "rishitasthana")
HIDE_LANGUAGES = {"Jupyter Notebook"}  # add names here to leave them out of the bar

MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
GREEN = ["#16212a", "#23501f", "#3f8f22", "#6fc21a", "#9fef00"]
LEVEL = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
         "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
FALLBACK = ["#5a9fd4", "#f7df1e", "#a78bfa", "#ed8b00", "#22d3ee"]


# ---------- data ----------
def gql(query):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": {"u": USER}}).encode(),
        headers={"Authorization": "bearer " + os.environ["GITHUB_TOKEN"],
                 "Content-Type": "application/json", "User-Agent": USER})
    with urllib.request.urlopen(req, timeout=30) as res:
        out = json.load(res)
    if out.get("errors") or not (out.get("data") or {}).get("user"):
        raise SystemExit(f"GitHub API error: {out.get('errors') or 'user not found'}")
    return out["data"]["user"]


def fetch():
    cal = ("contributionCalendar{totalContributions weeks{contributionDays"
           "{date weekday contributionCount contributionLevel}}}")
    user = gql("query($u:String!){user(login:$u){contributionsCollection{contributionYears "
               + cal + "}repositories(first:100,ownerAffiliations:OWNER,isFork:false,"
               "privacy:PUBLIC,orderBy:{field:PUSHED_AT,direction:DESC}){nodes{languages"
               "(first:20,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}}}")
    recent = user["contributionsCollection"]
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parts = []
    for y in recent["contributionYears"]:
        end = min(f"{y}-12-31T23:59:59Z", now)
        parts.append(f'y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{end}"){{{cal}}}')
    years = gql("query($u:String!){user(login:$u){" + " ".join(parts) + "}}") if parts else {}
    days = {}
    for c in list(years.values()) + [recent]:
        for w in c["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]
    sizes, colors = {}, {}
    for repo in user["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            name = e["node"]["name"]
            if name not in HIDE_LANGUAGES:
                sizes[name] = sizes.get(name, 0) + e["size"]
                colors[name] = e["node"]["color"]
    return {"weeks": recent["contributionCalendar"]["weeks"],
            "year_total": recent["contributionCalendar"]["totalContributions"],
            "days": days, "sizes": sizes, "colors": colors}


def streaks(days):
    """Return (current, longest). An empty today does not end the current streak."""
    longest = run = 0
    prev = None
    keys = sorted(days)
    for k in keys:
        d = dt.date.fromisoformat(k)
        joined = prev is not None and (d - prev).days == 1
        run = (run + 1 if joined else 1) if days[k] else 0
        longest = max(longest, run)
        prev = d
    current = 0
    if keys:
        d = dt.date.fromisoformat(keys[-1])
        if not days[keys[-1]]:
            d -= dt.timedelta(days=1)
        while days.get(d.isoformat(), 0):
            current += 1
            d -= dt.timedelta(days=1)
    return current, longest


def top_languages(sizes, colors, n=5):
    total = sum(sizes.values())
    if not total:
        return []
    top = sorted(sizes.items(), key=lambda s: -s[1])[:n]
    out = [(k, v / total * 100, colors.get(k) or FALLBACK[i]) for i, (k, v) in enumerate(top)]
    rest = 100 - sum(p for _, p, _ in out)
    if rest >= 0.5:
        out = out[:n - 1] + [("Other", 100 - sum(p for _, p, _ in out[:n - 1]), "#5c6b73")]
    return out


# ---------- drawing ----------
def save(name, h, label, css, body):
    with open(name, "w", encoding="utf-8") as f:
        f.write(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {h}" width="1000" height="{h}" '
            f'role="img" aria-label="{escape(label)}">\n<style>text{{font-family:{MONO}}}{css}'
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>\n"
            '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0d1a1c"/>'
            '<stop offset=".5" stop-color="#0d1117"/><stop offset="1" stop-color="#101a14"/></linearGradient></defs>\n'
            f'<rect x="1" y="1" width="998" height="{h - 2}" rx="22" fill="url(#bg)" stroke="#263238"/>\n'
            f"{body}\n</svg>\n")


def heading(title, right):
    return (f'<text x="40" y="42" font-size="14" letter-spacing="3" fill="#22d3ee">{title}</text>'
            f'<text x="960" y="42" text-anchor="end" font-size="14" fill="#8fa1ab">{right}</text>')


def month_labels(weeks, step, y):
    marks, last = [], None
    for i, w in enumerate(weeks):
        d = dt.date.fromisoformat(w["contributionDays"][0]["date"])
        if d.month != last:
            marks.append((40 + i * step, f"{d:%b}"))
            last = d.month
    if len(marks) > 1 and marks[1][0] - marks[0][0] < 40:
        marks.pop(0)  # only a sliver of the first month is visible
    return "".join(f'<text x="{x:.1f}" y="{y}" font-size="13" fill="#7d8b93">{m}</text>'
                   for x, m in marks if x <= 935)


def draw_city(data):
    rnd = random.Random(7)
    weeks = data["weeks"]
    step = 920 / max(1, len(weeks))
    totals = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    peak = max(totals + [1])
    b = heading("CONTRIBUTION.CITY", f'busiest week: {max(totals + [0])}')
    for _ in range(36):
        b += (f'<circle class="w" style="animation-delay:-{rnd.random() * 4:.1f}s" cx="{rnd.randint(40, 960)}" '
              f'cy="{rnd.randint(58, 130)}" r="1.3" fill="#cfe8ee"/>')
    b += '<circle cx="905" cy="82" r="17" fill="#c5f86b" fill-opacity=".85"/>'
    for i, t in enumerate(totals):
        x, w = 40 + i * step, step - 1.8
        if not t:  # quiet week: an empty lot
            b += f'<rect x="{x:.1f}" y="246" width="{w:.1f}" height="4" fill="#14252b"/>'
            continue
        h = 20 + 152 * math.sqrt(t / peak)
        y = 250 - h
        b += (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{["#16292f", "#19343d", "#1c3f3a"][i % 3]}"/>'
              f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="2.5" fill="{GREEN[max(1, math.ceil(4 * t / peak))]}"/>')
        for r in range(int((h - 10) // 10)):
            for q in (0, 1):
                if rnd.random() < 0.62:
                    blink = f' class="w" style="animation-delay:-{rnd.random() * 4:.1f}s"' if rnd.random() < 0.2 else ""
                    b += (f'<rect{blink} x="{x + 3 + q * 6:.1f}" y="{y + 8 + r * 10:.1f}" width="4" height="5" '
                          f'fill="{rnd.choice(["#9fef00", "#c5f86b", "#22d3ee"])}"/>')
    b += '<path d="M30 251H970" stroke="#2f4a4f" stroke-width="2"/>' + month_labels(weeks, step, 277)
    save("stats-city.svg", 300, f"Contributions per week over the last year, busiest week {max(totals + [0])}",
         ".w{animation:w 4s ease-in-out infinite}@keyframes w{50%{opacity:.2}}", b)


def milestone(n, steps):
    return next((s for s in steps if s > n), max(n, 1))


def draw_dials(data):
    total = sum(data["days"].values())
    current, longest = streaks(data["days"])
    goal_t = milestone(total, [50, 100, 250, 500, 1000, 2500, 5000, 10000])
    goal_l = milestone(longest, [7, 14, 30, 50, 100, 200, 365, 500, 1000])
    dials = [(total, "total contributions", f"next goal {goal_t:,}", "#9fef00", total / goal_t),
             (current, "current streak", f"best {longest}", "#22d3ee", current / max(longest, 1)),
             (longest, "longest streak", f"next goal {goal_l}", "#a78bfa", longest / goal_l)]
    langs = top_languages(data["sizes"], data["colors"])
    b, c = "", 2 * math.pi * 62
    for i, (v, label, sub, col, p) in enumerate(dials):
        cx, arc = 190 + i * 310, c * min(p, 1)
        b += f'<circle cx="{cx}" cy="100" r="62" fill="none" stroke="#16212a" stroke-width="11"/>'
        if v:
            b += (f'<circle class="d" cx="{cx}" cy="100" r="62" fill="none" stroke="{col}" stroke-width="11" '
                  f'stroke-linecap="round" stroke-dasharray="{arc:.1f} {c + 20:.1f}" transform="rotate(-90 {cx} 100)" '
                  f'style="--o:{arc:.1f}px;animation-delay:{i * .25}s"/>')
        b += (f'<text x="{cx}" y="111" text-anchor="middle" font-size="{32 if v < 10000 else 26}" font-weight="700" fill="#e6edf3">{v:,}</text>'
              f'<text x="{cx}" y="194" text-anchor="middle" font-size="16" fill="#dbe4ea">{label}</text>'
              f'<text x="{cx}" y="215" text-anchor="middle" font-size="13" fill="#8fa1ab">{sub}</text>')
    if langs:
        x = 40.0
        b += '<clipPath id="r"><rect x="40" y="242" width="920" height="12" rx="6"/></clipPath><g clip-path="url(#r)">'
        for _, p, col in langs:
            b += f'<rect x="{x:.1f}" y="242" width="{max(p * 9.2 - 2, 1):.1f}" height="12" fill="{col}"/>'
            x += p * 9.2
        b += "</g>"
        labels = [f"{n} {p:.0f}%" if p >= 1 else f"{n} <1%" for n, p, _ in langs]
        gap = 30
        width = sum(len(s) * 8.4 + 14 for s in labels) + gap * (len(labels) - 1)
        x = 500 - width / 2
        for s, (_, _, col) in zip(labels, langs):
            b += (f'<circle cx="{x + 5:.1f}" cy="278" r="5" fill="{col}"/><text x="{x + 16:.1f}" y="283" font-size="14" '
                  f'fill="#dbe4ea" textLength="{len(s) * 8.4:.1f}">{escape(s)}</text>')
            x += len(s) * 8.4 + 14 + gap
    save("stats-dials.svg", 306 if langs else 240,
         f"{total} total contributions, current streak {current} days, longest streak {longest} days",
         ".d{animation:d 1.6s ease-out both}@keyframes d{from{stroke-dashoffset:var(--o)}}", b)


def draw_scan(data):
    weeks = data["weeks"]
    step = 920 / max(1, len(weeks))
    size = step - 2.6
    b = heading("COMMIT.SCAN", f'{data["year_total"]:,} contributions in the last year')
    b += ('<defs><linearGradient id="sc"><stop offset="0" stop-color="#9fef00" stop-opacity="0"/>'
          '<stop offset="1" stop-color="#9fef00" stop-opacity=".4"/></linearGradient>'
          '<clipPath id="k"><rect x="36" y="56" width="928" height="134"/></clipPath></defs>')
    for i, w in enumerate(weeks):
        for d in w["contributionDays"]:
            b += (f'<rect x="{40 + i * step:.1f}" y="{62 + d["weekday"] * step:.1f}" width="{size:.1f}" '
                  f'height="{size:.1f}" rx="3" fill="{GREEN[LEVEL[d["contributionLevel"]]]}"/>')
    b += ('<g clip-path="url(#k)"><g class="b"><rect x="-70" y="58" width="110" height="130" fill="url(#sc)"/>'
          '<rect x="39" y="58" width="2" height="130" fill="#c5f86b"/></g></g>')
    b += month_labels(weeks, step, 210)
    save("stats-scan.svg", 230, f'{data["year_total"]} contributions in the last year',
         ".b{animation:b 6.5s linear infinite}@keyframes b{0%{transform:translateX(0)}"
         "80%,100%{transform:translateX(1040px)}}", b)


if __name__ == "__main__":
    data = fetch()
    draw_city(data)
    draw_dials(data)
    draw_scan(data)
    print("Updated stats for", USER)
