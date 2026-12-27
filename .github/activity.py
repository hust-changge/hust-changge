"""Render the anonymous GitHub calendar and public repository metadata."""
from collections import Counter
from datetime import date, datetime, timezone
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen
from xml.etree import ElementTree
from xml.sax.saxutils import escape

USER = "hust-changge"


def read(url):
    request = Request(url, headers={"User-Agent": "public-profile-calendar"})
    if url.startswith("https://api.github.com/") and os.getenv("GH_TOKEN"):
        request.add_unredirected_header("Authorization", "Bearer " + os.environ["GH_TOKEN"])
    with urlopen(request, timeout=30) as response:
        return response.read().decode()


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.counts = {}
        self.key = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "td" and "data-date" in a:
            self.cells[a["id"]] = date.fromisoformat(a["data-date"]), int(a["data-level"])
        if tag == "tool-tip":
            self.key = a.get("for")

    def handle_data(self, data):
        if self.key in self.cells:
            match = re.match(r"(No|[\d,]+) contributions? on ", data.strip())
            if match:
                self.counts[self.key] = int(match[1].replace(",", "").replace("No", "0"))

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.key = None


def calendar():
    html = read(f"https://github.com/users/{USER}/contributions")
    parser = Calendar()
    parser.feed(html)
    last = max(day for day, level in parser.cells.values())
    days = {day: (level, parser.counts[key]) for key, (day, level) in parser.cells.items()}
    total = sum(n for level, n in days.values())
    heading = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    if not heading or int(heading[1].replace(",", "")) != total:
        raise ValueError("Daily counts disagree with GitHub")
    if len(days) < 365 or abs((datetime.now(timezone.utc).date() - last).days) > 1:
        raise ValueError("Incomplete or stale calendar")
    start = min(days)
    offset = (start.weekday() + 1) % 7
    grid = {divmod((d - start).days + offset, 7): level for d, (level, n) in days.items()}
    return start, last, total, grid


def repositories():
    api = f"https://api.github.com/users/{USER}"
    expected = json.loads(read(api))["public_repos"]
    repos = {}
    page = 1
    while True:
        batch = json.loads(read(f"{api}/repos?type=owner&per_page=100&page={page}"))
        repos.update({r["id"]: r for r in batch if not r["private"]})
        if len(batch) < 100:
            break
        page += 1
    if len(repos) != expected:
        raise ValueError("Incomplete public repository list")
    languages = Counter(r["language"] for r in repos.values() if r["language"])
    top = sorted(languages.items(), key=lambda pair: (-pair[1], pair[0]))[:4]
    return expected, sum(r["stargazers_count"] for r in repos.values()), top


def route(grid):
    # Cross each week once, visiting its active days from one end to the other.
    y = 3
    points = [(-6, y)]
    for x in range(-5, max(x for x, y in grid) + 8):
        points.append((x, y))
        rows = [r for r in range(7) if grid.get((x, r))]
        if rows:
            for target in sorted({min(rows), max(rows)}, key=lambda r: abs(r - y)):
                while y != target:
                    y += 1 if target > y else -1
                    points.append((x, y))
    return points


def render():
    start, last, total, grid = calendar()
    repos, stars, top = repositories()
    path = route(grid)
    hits = {}
    for i, point in enumerate(path):
        hits.setdefault(point, i)
    steps = len(path) + 7
    seconds = steps * .14
    width = 16 * (max(x for x, y in grid) + 1)
    left = (960 - width) // 2
    frames = []
    for i, (x, y) in enumerate(path):
        if 0 < i < len(path)-1 and (path[i-1][0] == path[i+1][0] or path[i-1][1] == path[i+1][1]):
            continue
        frames.append(f"{100*i/steps:.4f}%{{transform:translate({16*x}px,{16*y}px)}}")
    frames.append(f"100%{{transform:translate({16*path[-1][0]}px,{16*path[-1][1]}px)}}")
    css = """
    .paper{fill:#f5f7fa} text{font-family:Arial,sans-serif;fill:#15171c}
    .label{font-size:16px;fill:#546071} .value{font-size:32px;font-weight:600}
    .d0{fill:#e2e7ef}.d1{fill:#91dce5}.d2{fill:#32baca}.d3{fill:#387bff}.d4{fill:#9257e6}
    .head{fill:#15171c}.eye{fill:white}.snake{display:none}
    @media(prefers-color-scheme:dark){
      .paper{fill:#15191f}text,.head{fill:#f5f7fa}.eye{fill:#15191f}
      .label{fill:#abb6c6}.d0{fill:#29313d}.d1{fill:#237581}.d4{fill:#b18aff}
    }
    """
    motion = [f"@keyframes glide{{{''.join(frames)}}}",
              f".snake{{display:inline;animation:glide {seconds}s linear infinite both}}"]
    tiles = []
    for (x, y), level in sorted(grid.items()):
        pos = f'x="{x*16}" y="{y*16}" width="13" height="13" rx="3"'
        tiles.append(f'<rect {pos} class="d0"/>')
        if level:
            hit = hits[x, y]
            motion.append(f"@keyframes eat{hit}{{0%,{100*hit/steps:.3f}%{{opacity:1}}"
                          f"{100*(hit+1)/steps:.3f}% ,{100*(steps-4)/steps:.3f}%{{opacity:0}}100%{{opacity:1}}}}")
            motion.append(f".p{hit}{{animation:eat{hit} {seconds}s linear infinite}}")
            tiles.append(f'<rect {pos} class="d{level} p{hit}"/>')
    for i, color in enumerate(["#965deb", "#6378ff", "#387bff", "#00aec3"]):
        tiles.append(f'<circle class="snake" cx="6.5" cy="6.5" r="{4+i}" fill="{color}" style="animation-delay:{(4-i)*.14:.2f}s"/>')
    tiles.append('<g class="snake"><rect class="head" x="-1" y="-1" width="15" height="15" rx="6"/>'
                 '<circle class="eye" cx="9" cy="4" r="1.4"/><circle class="eye" cx="9" cy="9" r="1.4"/></g>')
    labels = []
    for x, label, value in [(left,"Contributions",total),(260,"Public repos",repos),(458,"Stars",stars)]:
        labels.append(f'<text class="label" x="{x}" y="39">{label}</text><text class="value" x="{x}" y="79">{value}</text>')
    langs = " · ".join(f"{name} {count}" for name, count in top)
    labels.append(f'<text class="label" x="554" y="39">Top languages by repo</text>'
                  f'<text x="554" y="76" font-size="18" font-weight="600">{escape(langs)}</text>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 270" role="img">
    <title>{total} contributions, {repos} public repos, {stars} stars. {escape(langs)}</title>
    <style>{css}@media(prefers-reduced-motion:no-preference){{{''.join(motion)}}}</style>
    <rect class="paper" width="960" height="270" rx="14"/>
    {''.join(labels)}
    <svg x="{left}" y="100" width="{width}" height="116" overflow="hidden">
      <g transform="translate(0 2)">{''.join(tiles)}</g>
    </svg>
    <text class="label" x="{left}" y="245">{start:%b %d, %Y} – {last:%b %d, %Y}</text>
    </svg>"""


if __name__ == "__main__":
    svg = render()
    ElementTree.fromstring(svg)
    Path("activity.svg").write_text(svg)
