"""Generate live, animated GitHub profile SVG cards using only the Python standard library.

Uses public GitHub REST API data for stats, language breakdown, and recent repository pushes.
When GITHUB_TOKEN is available (for example inside GitHub Actions), it also queries the
contribution calendar via GraphQL to render the real 52-week heatmap.
"""

from __future__ import annotations

from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request

USERNAME = os.environ.get("GITHUB_PROFILE_USER", "Rattnakvisal")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "assets" / "generated"

LANG_COLORS = {
    "Dart": "#38BDF8",
    "Blade": "#F472B6",
    "PHP": "#818CF8",
    "C#": "#60A5FA",
    "JavaScript": "#FACC15",
    "TypeScript": "#3178C6",
    "CSS": "#22D3EE",
    "HTML": "#FB923C",
    "Python": "#4ADE80",
    "Java": "#F97316",
    "Kotlin": "#A78BFA",
    "C++": "#F43F5E",
    "Shell": "#34D399",
    "Dockerfile": "#0EA5E9",
}

HEAT_COLORS = ["#111C30", "#0E4449", "#146C6E", "#1FA69A", "#5EEAD4"]


def api_get(url: str):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Rattnakvisal-Profile-Generator",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_contributions_graphql() -> dict | None:
    if not TOKEN:
        return None
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": USERNAME}}).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {TOKEN}",
        "Content-Type": "application/json",
        "User-Agent": "Rattnakvisal-Profile-Generator",
    }
    req = urllib.request.Request("https://api.github.com/graphql", data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    except (urllib.error.URLError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"WARN: GraphQL contribution calendar unavailable ({exc}); using repo activity view.", file=sys.stderr)
        return None


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def short_date(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except ValueError:
        return iso[:10]


def level_index(level_name: str) -> int:
    mapping = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    return mapping.get(level_name, 0)


def build_stats_svg(user: dict, repos: list[dict], contrib_total: int | None, updated: str) -> str:
    own_repos = [r for r in repos if not r.get("fork")]
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in own_repos)
    total_forks = sum(int(r.get("forks_count", 0)) for r in own_repos)
    followers = int(user.get("followers", 0))
    public_repos = int(user.get("public_repos", len(own_repos)))
    # Count repos pushed within the last 90 days relative to generation time.
    now = datetime.now(timezone.utc)
    active_90d = 0
    for r in own_repos:
        pushed = r.get("pushed_at")
        if not pushed:
            continue
        dt = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
        if (now - dt).days <= 90:
            active_90d += 1

    if contrib_total is not None:
        fourth_label = "CONTRIBUTIONS (1Y)"
        fourth_value = f"{contrib_total:,}"
        fourth_color = "#5EEAD4"
    else:
        fourth_label = "ACTIVE REPOS (90D)"
        fourth_value = f"{active_90d}/{len(own_repos)}"
        fourth_color = "#5EEAD4"

    ring_ratio = min(1.0, max(0.18, active_90d / max(1, len(own_repos))))
    circumference = 2 * 3.14159265 * 44
    dash_target = round(circumference * ring_ratio, 1)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="585" height="214" viewBox="0 0 585 214" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">GitHub Stats for {esc(USERNAME)}</title>
  <desc id="desc">Public repositories: {public_repos}, stars: {total_stars}, forks: {total_forks}, followers: {followers}.</desc>
  <defs>
    <linearGradient id="st-bg" x1="0" y1="0" x2="585" y2="214" gradientUnits="userSpaceOnUse">
      <stop stop-color="#0B1222"/><stop offset="1" stop-color="#0E1930"/>
    </linearGradient>
    <linearGradient id="st-accent" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#2DD4BF"/><stop offset="1" stop-color="#818CF8"/>
    </linearGradient>
  </defs>
  <style>
    /* Animate subtle opacity pulse only — avoid CSS transform overriding SVG translate() coordinates. */
    .ring-arc {{ stroke-dasharray: {dash_target:.1f} {circumference:.1f}; animation: ringGlow 3.6s ease-in-out infinite; }}
    .dot-live {{ transform-box: fill-box; transform-origin: center; animation: pulse 2.4s ease-in-out infinite; }}
    .stat-card {{ animation: cardPulse 5s ease-in-out infinite; }}
    .r2 {{ animation-delay: -1.2s; }} .r3 {{ animation-delay: -2.4s; }} .r4 {{ animation-delay: -3.6s; }}
    @keyframes ringGlow {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.72; }} }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; transform: scale(1); }} 50% {{ opacity: 0.45; transform: scale(0.8); }} }}
    @keyframes cardPulse {{ 0%, 100% {{ stroke-opacity: 0.65; }} 50% {{ stroke-opacity: 1; }} }}
    @media (prefers-reduced-motion: reduce) {{ .ring-arc, .dot-live, .stat-card {{ animation: none !important; }} }}
  </style>
  <rect width="585" height="214" rx="18" fill="url(#st-bg)"/>
  <rect x="1" y="1" width="583" height="212" rx="17" stroke="#1E2E4A" stroke-width="1.4"/>
  <rect x="0" y="0" width="585" height="3" rx="1.5" fill="url(#st-accent)"/>

  <g font-family="'Segoe UI', -apple-system, Roboto, Helvetica, Arial, sans-serif">
    <circle class="dot-live" cx="28" cy="30" r="4" fill="#4ADE80"/>
    <text x="41" y="34" fill="#5EEAD4" font-family="'Cascadia Code', Consolas, monospace" font-size="11.5" font-weight="600" letter-spacing="1.4">GITHUB OVERVIEW</text>
    <text x="557" y="34" text-anchor="end" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">UPDATED {esc(updated)}</text>

    <!-- Stat grid (left) -->
    <g transform="translate(26 56)">
      <rect class="stat-card" width="186" height="62" rx="12" fill="#121F36" stroke="#2DD4BF" stroke-opacity="0.7"/>
      <text x="16" y="23" fill="#94A3B8" font-family="'Cascadia Code', Consolas, monospace" font-size="10" font-weight="600">PUBLIC REPOS</text>
      <text x="16" y="48" fill="#F8FAFC" font-size="24" font-weight="700">{public_repos}</text>
    </g>
    <g transform="translate(224 56)">
      <rect class="stat-card r2" width="186" height="62" rx="12" fill="#121F36" stroke="#FBBF24" stroke-opacity="0.7"/>
      <text x="16" y="23" fill="#94A3B8" font-family="'Cascadia Code', Consolas, monospace" font-size="10" font-weight="600">TOTAL STARS</text>
      <text x="16" y="48" fill="#FBBF24" font-size="24" font-weight="700">{total_stars}</text>
    </g>
    <g transform="translate(26 129)">
      <rect class="stat-card r3" width="186" height="62" rx="12" fill="#121F36" stroke="#38BDF8" stroke-opacity="0.7"/>
      <text x="16" y="23" fill="#94A3B8" font-family="'Cascadia Code', Consolas, monospace" font-size="10" font-weight="600">FOLLOWERS / FORKS</text>
      <text x="16" y="48" fill="#7DD3FC" font-size="24" font-weight="700">{followers} <tspan fill="#64748B" font-size="14">/ {total_forks}</tspan></text>
    </g>
    <g transform="translate(224 129)">
      <rect class="stat-card r4" width="186" height="62" rx="12" fill="#121F36" stroke="#818CF8" stroke-opacity="0.7"/>
      <text x="16" y="23" fill="#94A3B8" font-family="'Cascadia Code', Consolas, monospace" font-size="10" font-weight="600">{esc(fourth_label)}</text>
      <text x="16" y="48" fill="{fourth_color}" font-size="24" font-weight="700">{esc(fourth_value)}</text>
    </g>

    <!-- Activity ring (right) -->
    <g transform="translate(496 124)">
      <circle cx="0" cy="0" r="44" stroke="#1E2E4A" stroke-width="8" fill="none"/>
      <circle class="ring-arc" cx="0" cy="0" r="44" stroke="url(#st-accent)" stroke-width="8" stroke-linecap="round" fill="none"
              transform="rotate(-90)" stroke-dasharray="{dash_target:.1f} {circumference:.1f}"/>
      <text x="0" y="3" text-anchor="middle" fill="#F8FAFC" font-size="19" font-weight="700">{round(ring_ratio * 100)}%</text>
      <text x="0" y="19" text-anchor="middle" fill="#94A3B8" font-family="'Cascadia Code', Consolas, monospace" font-size="9">ACTIVE 90D</text>
      <text x="0" y="66" text-anchor="middle" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="9.5">@{esc(USERNAME)}</text>
    </g>
  </g>
</svg>
"""


def build_languages_svg(lang_totals: dict[str, int]) -> str:
    sorted_langs = sorted(lang_totals.items(), key=lambda kv: kv[1], reverse=True)
    # Show top 6 languages across repos and compute percentages over the full byte total.
    grand_total = max(1, sum(v for _, v in sorted_langs))
    top = sorted_langs[:6]
    other_langs = sorted_langs[6:]
    other_bytes = sum(v for _, v in other_langs)
    other_pct = (other_bytes / grand_total) * 100

    # Stacked top progress bar segments (include explicit "Other" slice so the bar totals 100%).
    bar_x = 26.0
    bar_w = 533.0
    segments = []
    bar_items = list(top)
    if other_bytes > 0:
        bar_items.append(("Other", other_bytes))
    for name, val in bar_items:
        seg_w = max(3.0, (val / grand_total) * bar_w)
        if bar_x + seg_w > 26 + bar_w:
            seg_w = (26 + bar_w) - bar_x
        if seg_w <= 0:
            break
        color = "#475569" if name == "Other" else LANG_COLORS.get(name, "#94A3B8")
        segments.append(f'<rect x="{bar_x:.1f}" y="50" width="{seg_w:.1f}" height="10" fill="{color}"/>')
        bar_x += seg_w

    rows_svg = []
    for idx, (name, val) in enumerate(top):
        pct = (val / grand_total) * 100
        col = idx % 2
        row = idx // 2
        x = 26 + col * 274
        y = 75 + row * 37
        color = LANG_COLORS.get(name, "#94A3B8")
        fill_w = max(6.0, (pct / 100.0) * 258.0)
        delay = f"{idx * 0.12:.2f}s"
        rows_svg.append(
            f'<g transform="translate({x} {y})">'
            f'<circle cx="6" cy="8" r="4" fill="{color}"/>'
            f'<text x="17" y="12" fill="#E2E8F0" font-size="12.5" font-weight="600">{esc(name)}</text>'
            f'<text x="258" y="12" text-anchor="end" fill="#94A3B8" font-family="\'Cascadia Code\', Consolas, monospace" font-size="11">{pct:.1f}%</text>'
            f'<rect x="0" y="19" width="258" height="6" rx="3" fill="#182640"/>'
            f'<rect class="lang-bar" style="animation-delay:{delay}" x="0" y="19" width="{fill_w:.1f}" height="6" rx="3" fill="{color}"/>'
            f"</g>"
        )

    other_caption = ""
    if other_langs:
        preview_names = ", ".join(name for name, _ in other_langs[:4])
        other_caption = (
            f'<text x="26" y="198" fill="#64748B" font-family="\'Cascadia Code\', Consolas, monospace" font-size="9.8">'
            f'+ {len(other_langs)} other ({other_pct:.1f}%): {esc(preview_names)}'
            f'</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="585" height="214" viewBox="0 0 585 214" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">Top Languages Across Public Repositories</title>
  <desc id="desc">Language share by repository byte counts from GitHub API.</desc>
  <defs>
    <linearGradient id="lg-bg" x1="0" y1="0" x2="585" y2="214" gradientUnits="userSpaceOnUse">
      <stop stop-color="#0B1222"/><stop offset="1" stop-color="#0E1930"/>
    </linearGradient>
    <linearGradient id="lg-accent" x1="0" y1="0" x2="585" y2="0" gradientUnits="userSpaceOnUse">
      <stop stop-color="#38BDF8"/><stop offset="1" stop-color="#A78BFA"/>
    </linearGradient>
    <clipPath id="stack-clip"><rect x="26" y="50" width="533" height="10" rx="5"/></clipPath>
  </defs>
  <style>
    /* Keep bars full-width on frame 0 and shimmer gently for live feel. */
    .lang-bar {{ animation: barBreath 4s ease-in-out infinite; }}
    @keyframes barBreath {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.72; }} }}
    @media (prefers-reduced-motion: reduce) {{ .lang-bar {{ animation: none !important; }} }}
  </style>
  <rect width="585" height="214" rx="18" fill="url(#lg-bg)"/>
  <rect x="1" y="1" width="583" height="212" rx="17" stroke="#1E2E4A" stroke-width="1.4"/>
  <rect x="0" y="0" width="585" height="3" rx="1.5" fill="url(#lg-accent)"/>

  <g font-family="'Segoe UI', -apple-system, Roboto, Helvetica, Arial, sans-serif">
    <text x="26" y="34" fill="#7DD3FC" font-family="'Cascadia Code', Consolas, monospace" font-size="11.5" font-weight="600" letter-spacing="1.4">LANGUAGE MIX (REPO BYTES)</text>
    <text x="559" y="34" text-anchor="end" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">ALL REPOS · LIVE API</text>
    <rect x="26" y="50" width="533" height="10" rx="5" fill="#182640"/>
    <g clip-path="url(#stack-clip)">{"".join(segments)}</g>
    {"".join(rows_svg)}
    {other_caption}
  </g>
</svg>
"""


def compute_streaks(weeks: list[dict]) -> tuple[int, int, int, int, str]:
    """Return (current_streak, longest_streak, active_days, peak_count, peak_date)."""
    days = []
    for week in weeks:
        for day in week.get("contributionDays", []):
            days.append((day.get("date", ""), int(day.get("contributionCount", 0))))
    days.sort(key=lambda item: item[0])

    active_days = sum(1 for _, c in days if c > 0)
    longest = 0
    running = 0
    peak_count = 0
    peak_date = "—"
    for dt, count in days:
        if count > peak_count:
            peak_count = count
            peak_date = dt
        if count > 0:
            running += 1
            if running > longest:
                longest = running
        else:
            running = 0

    # Walk backwards; skip a trailing zero on the final day so today before committing
    # doesn't erase an active streak ending yesterday.
    idx = len(days) - 1
    if idx >= 0 and days[idx][1] == 0:
        idx -= 1
    current = 0
    while idx >= 0 and days[idx][1] > 0:
        current += 1
        idx -= 1

    peak_label = short_date(peak_date) if peak_count > 0 else "—"
    return current, longest, active_days, peak_count, peak_label


def build_heatmap_svg(calendar: dict, updated: str) -> str:
    weeks = calendar.get("weeks", [])[-52:]
    total = int(calendar.get("totalContributions", 0))
    current_streak, longest_streak, active_days, peak_count, peak_label = compute_streaks(weeks)

    cell = 15
    gap = 5
    start_x = 80
    start_y = 76
    cells = []
    month_labels = []
    prev_month = None
    for w_idx, week in enumerate(weeks):
        w_days = week.get("contributionDays", [])
        if w_days and w_days[0].get("date"):
            try:
                m_dt = datetime.fromisoformat(w_days[0]["date"])
                m_key = (m_dt.year, m_dt.month)
                # Leave room between adjacent month labels at the left edge.
                if m_key != prev_month and (w_idx == 0 or w_idx >= 2):
                    mx = start_x + w_idx * (cell + gap)
                    month_labels.append(f'<text x="{mx}" y="64">{m_dt.strftime("%b")}</text>')
                    prev_month = m_key
            except ValueError:
                pass
        for d_idx, day in enumerate(w_days):
            lvl = level_index(day.get("contributionLevel", "NONE"))
            fill = HEAT_COLORS[lvl]
            cx = start_x + w_idx * (cell + gap)
            cy = start_y + d_idx * (cell + gap)
            cls = f' class="cell-wave" style="animation-delay:{(w_idx * 0.06):.2f}s"' if lvl > 0 else ""
            cells.append(f'<rect x="{cx}" y="{cy}" width="{cell}" height="{cell}" rx="3.5" fill="{fill}"{cls}/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="270" viewBox="0 0 1200 270" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">Contribution Activity Heatmap</title>
  <desc id="desc">{total} GitHub contributions across the last 52 weeks for {esc(USERNAME)}. Active days: {active_days}, longest streak: {longest_streak} days, current streak: {current_streak} days.</desc>
  <defs>
    <linearGradient id="hm-bg" x1="0" y1="0" x2="1200" y2="270" gradientUnits="userSpaceOnUse">
      <stop stop-color="#0B1222"/><stop offset="1" stop-color="#0A1526"/>
    </linearGradient>
    <linearGradient id="hm-line" x1="0" y1="0" x2="1200" y2="0" gradientUnits="userSpaceOnUse">
      <stop stop-color="#2DD4BF"/><stop offset="0.5" stop-color="#38BDF8"/><stop offset="1" stop-color="#818CF8"/>
    </linearGradient>
    <linearGradient id="scan-grad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#5EEAD4" stop-opacity="0"/>
      <stop offset="50%" stop-color="#5EEAD4" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#5EEAD4" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <style>
    .cell-wave {{ animation: shimmer 4.6s ease-in-out infinite; }}
    .scan-bar {{ animation: scan 7.5s linear infinite; }}
    @keyframes shimmer {{ 0%, 100% {{ opacity: 0.8; }} 50% {{ opacity: 1; }} }}
    @keyframes scan {{ from {{ transform: translateX(-80px); opacity: 0; }} 12%, 88% {{ opacity: 1; }} to {{ transform: translateX(1090px); opacity: 0; }} }}
    @media (prefers-reduced-motion: reduce) {{ .cell-wave, .scan-bar {{ animation: none !important; }} .scan-bar {{ opacity: 0; }} }}
  </style>
  <rect width="1200" height="270" rx="18" fill="url(#hm-bg)"/>
  <rect x="1" y="1" width="1198" height="268" rx="17" stroke="#1E2E4A" stroke-width="1.4"/>
  <rect x="0" y="0" width="1200" height="3" rx="1.5" fill="url(#hm-line)"/>

  <g font-family="'Segoe UI', Arial, sans-serif">
    <text x="32" y="36" fill="#5EEAD4" font-family="'Cascadia Code', Consolas, monospace" font-size="11.5" font-weight="600" letter-spacing="1.4">CONTRIBUTION WAVE · 52 WEEKS</text>
    <text x="1168" y="36" text-anchor="end" fill="#E2E8F0" font-family="'Cascadia Code', Consolas, monospace" font-size="12" font-weight="600">{total:,} contributions · updated {esc(updated)}</text>
    <g fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">
      {"".join(month_labels)}
      <text x="32" y="106">Mon</text>
      <text x="32" y="146">Wed</text>
      <text x="32" y="186">Fri</text>
    </g>
    {"".join(cells)}
    <rect class="scan-bar" x="80" y="72" width="56" height="148" rx="8" fill="url(#scan-grad)"/>

    <!-- Streak & peak metrics computed directly from GitHub calendar -->
    <g transform="translate(80 232)" font-family="'Cascadia Code', Consolas, monospace" font-size="10.5">
      <text x="0" y="12" fill="#94A3B8">CURRENT STREAK <tspan fill="#5EEAD4" font-weight="700">{current_streak}d</tspan></text>
      <text x="180" y="12" fill="#94A3B8">LONGEST <tspan fill="#7DD3FC" font-weight="700">{longest_streak}d</tspan></text>
      <text x="315" y="12" fill="#94A3B8">ACTIVE DAYS <tspan fill="#C4B5FD" font-weight="700">{active_days}</tspan></text>
      <text x="475" y="12" fill="#94A3B8">PEAK DAY <tspan fill="#FCD34D" font-weight="700">{peak_count} ({esc(peak_label)})</tspan></text>
    </g>

    <g transform="translate(996 232)" font-family="'Cascadia Code', Consolas, monospace" font-size="10" fill="#64748B">
      <text x="0" y="12">Less</text>
      <rect x="34" y="2" width="12" height="12" rx="3" fill="{HEAT_COLORS[0]}"/>
      <rect x="50" y="2" width="12" height="12" rx="3" fill="{HEAT_COLORS[1]}"/>
      <rect x="66" y="2" width="12" height="12" rx="3" fill="{HEAT_COLORS[2]}"/>
      <rect x="82" y="2" width="12" height="12" rx="3" fill="{HEAT_COLORS[3]}"/>
      <rect x="98" y="2" width="12" height="12" rx="3" fill="{HEAT_COLORS[4]}"/>
      <text x="118" y="12">More</text>
    </g>
  </g>
</svg>
"""


def build_repo_pulse_svg(repos: list[dict], updated: str) -> str:
    """Fallback activity view when GITHUB_TOKEN is absent (no fabricated contribution counts)."""
    own = [r for r in repos if not r.get("fork") and r.get("name") != USERNAME]
    own.sort(key=lambda r: r.get("pushed_at", ""), reverse=True)
    recent = own[:6]
    now = datetime.now(timezone.utc)

    cards = []
    for idx, repo in enumerate(recent):
        col = idx % 3
        row = idx // 3
        x = 28 + col * 388
        y = 60 + row * 82
        name = repo.get("name", "")
        lang = repo.get("language") or "Code"
        color = LANG_COLORS.get(lang, "#5EEAD4")
        stars = int(repo.get("stargazers_count", 0))
        pushed_iso = repo.get("pushed_at", "")
        pushed_label = short_date(pushed_iso)
        try:
            days_ago = max(0, (now - datetime.fromisoformat(pushed_iso.replace("Z", "+00:00"))).days)
            recency_label = "today" if days_ago == 0 else f"{days_ago}d ago"
            fresh_pct = max(0.14, 1.0 - min(days_ago, 240) / 260.0)
        except ValueError:
            recency_label = pushed_label
            fresh_pct = 0.25
        bar_w = round(fresh_pct * 332.0, 1)
        delay = f"{idx * 0.14:.2f}s"

        cards.append(
            f'<g transform="translate({x} {y})">'
            f'<rect width="368" height="68" rx="12" fill="#101A2F" stroke="#223552"/>'
            f'<circle cx="18" cy="24" r="4" fill="{color}"/>'
            f'<text x="30" y="28" fill="#F8FAFC" font-size="13.5" font-weight="700">{esc(name[:26])}</text>'
            f'<text x="350" y="27" text-anchor="end" fill="#FBBF24" font-family="\'Cascadia Code\', Consolas, monospace" font-size="10.5">★ {stars}</text>'
            f'<text x="18" y="46" fill="#94A3B8" font-family="\'Cascadia Code\', Consolas, monospace" font-size="10">{esc(lang)} · pushed {esc(pushed_label)} ({esc(recency_label)})</text>'
            f'<rect x="18" y="54" width="332" height="4" rx="2" fill="#1A2942"/>'
            f'<rect class="pulse-bar" style="animation-delay:{delay}" x="18" y="54" width="{bar_w:.1f}" height="4" rx="2" fill="{color}"/>'
            f"</g>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="236" viewBox="0 0 1200 236" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">Recent Repository Activity Pulse</title>
  <desc id="desc">Most recently pushed repositories for {esc(USERNAME)} from the GitHub API.</desc>
  <defs>
    <linearGradient id="rp-bg" x1="0" y1="0" x2="1200" y2="236" gradientUnits="userSpaceOnUse">
      <stop stop-color="#0B1222"/><stop offset="1" stop-color="#0A1526"/>
    </linearGradient>
    <linearGradient id="rp-line" x1="0" y1="0" x2="1200" y2="0" gradientUnits="userSpaceOnUse">
      <stop stop-color="#2DD4BF"/><stop offset="0.5" stop-color="#38BDF8"/><stop offset="1" stop-color="#818CF8"/>
    </linearGradient>
  </defs>
  <style>
    .pulse-bar {{ animation: barBreath 3.8s ease-in-out infinite; }}
    .live-ind {{ transform-box: fill-box; transform-origin: center; animation: beat 2.2s ease-in-out infinite; }}
    @keyframes barBreath {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.65; }} }}
    @keyframes beat {{ 0%, 100% {{ opacity: 1; transform: scale(1); }} 50% {{ opacity: 0.4; transform: scale(0.75); }} }}
    @media (prefers-reduced-motion: reduce) {{ .pulse-bar, .live-ind {{ animation: none !important; }} }}
  </style>
  <rect width="1200" height="236" rx="18" fill="url(#rp-bg)"/>
  <rect x="1" y="1" width="1198" height="234" rx="17" stroke="#1E2E4A" stroke-width="1.4"/>
  <rect x="0" y="0" width="1200" height="3" rx="1.5" fill="url(#rp-line)"/>
  <g font-family="'Segoe UI', -apple-system, Roboto, Helvetica, Arial, sans-serif">
    <circle class="live-ind" cx="34" cy="31" r="4" fill="#2DD4BF"/>
    <text x="48" y="35" fill="#5EEAD4" font-family="'Cascadia Code', Consolas, monospace" font-size="11.5" font-weight="600" letter-spacing="1.4">RECENT REPOSITORY PULSE</text>
    <text x="1172" y="35" text-anchor="end" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">LIVE GITHUB API · UPDATED {esc(updated)}</text>
    {"".join(cards)}
  </g>
</svg>
"""


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    user = api_get(f"https://api.github.com/users/{USERNAME}")
    repos = api_get(f"https://api.github.com/users/{USERNAME}/repos?per_page=100&sort=pushed")

    lang_totals: dict[str, int] = {}
    for repo in repos:
        if repo.get("fork"):
            continue
        langs_url = repo.get("languages_url")
        if not langs_url:
            continue
        try:
            langs = api_get(langs_url)
            for name, byte_count in langs.items():
                lang_totals[name] = lang_totals.get(name, 0) + int(byte_count)
        except urllib.error.URLError as exc:
            print(f"WARN: skipped languages for {repo.get('name')}: {exc}", file=sys.stderr)

    calendar = fetch_contributions_graphql()
    contrib_total = int(calendar["totalContributions"]) if calendar else None

    (OUT_DIR / "github-stats.svg").write_text(build_stats_svg(user, repos, contrib_total, updated), encoding="utf-8")
    (OUT_DIR / "languages.svg").write_text(build_languages_svg(lang_totals), encoding="utf-8")
    if calendar:
        activity_svg = build_heatmap_svg(calendar, updated)
    else:
        activity_svg = build_repo_pulse_svg(repos, updated)
    (OUT_DIR / "activity-pulse.svg").write_text(activity_svg, encoding="utf-8")

    print(f"Generated live SVGs in {OUT_DIR} for @{USERNAME} (repos={len(repos)}, languages={len(lang_totals)}, graphql={bool(calendar)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
