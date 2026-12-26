"""Generate live, animated GitHub profile SVG cards using only the Python standard library.

Uses public GitHub REST API data for engineering snapshot stats, app-repo language mix,
and the 6 most recently pushed projects. When GITHUB_TOKEN is available (for example inside
GitHub Actions), it also queries the GraphQL contribution calendar to render the real
52-week heatmap and yearly velocity metrics.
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

# Verified live web deployments shown with a LIVE badge even before repo homepage metadata is fixed.
VERIFIED_LIVE_REPOS = {"Task-Manager", "Portfolio"}

# Fallback summaries used only when a public repository has no GitHub description set yet.
FALLBACK_DESCRIPTIONS = {
    "Country-Explorer": "React country search, region filters, and saved favorites UI",
}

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
        print(f"WARN: GraphQL contribution calendar unavailable ({exc}).", file=sys.stderr)
        return None


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def truncate(text: str, limit: int) -> str:
    """Truncate on a word boundary so SVG card summaries never clip mid-word."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[: max(1, limit - 1)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" .,;-") + "…"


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

    # Skip a trailing zero on today so a streak ending yesterday stays counted until midnight UTC.
    idx = len(days) - 1
    if idx >= 0 and days[idx][1] == 0:
        idx -= 1
    current = 0
    while idx >= 0 and days[idx][1] > 0:
        current += 1
        idx -= 1

    peak_label = short_date(peak_date) if peak_count > 0 else "—"
    return current, longest, active_days, peak_count, peak_label


def build_stats_svg(
    user: dict,
    project_repos: list[dict],
    lang_count: int,
    calendar: dict | None,
    updated: str,
) -> str:
    """Highlight engineering velocity (contributions, active days, shipped projects) over vanity metrics."""
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in project_repos)
    followers = int(user.get("followers", 0))
    now = datetime.now(timezone.utc)
    active_90d = 0
    for r in project_repos:
        pushed = r.get("pushed_at")
        if not pushed:
            continue
        dt = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
        if (now - dt).days <= 90:
            active_90d += 1

    if calendar:
        weeks = calendar.get("weeks", [])[-52:]
        contrib_total = int(calendar.get("totalContributions", 0))
        _, longest_streak, active_days, _, _ = compute_streaks(weeks)
        tiles = [
            ("CONTRIBUTIONS (1Y)", f"{contrib_total:,}", "#5EEAD4", "#2DD4BF"),
            ("ACTIVE DAYS (1Y)", f"{active_days}", "#7DD3FC", "#38BDF8"),
            ("SHIPPED PROJECTS", f"{len(project_repos)}", "#F8FAFC", "#818CF8"),
            ("LONGEST STREAK", f"{longest_streak}d", "#FCD34D", "#F59E0B"),
        ]
    else:
        tiles = [
            ("SHIPPED PROJECTS", f"{len(project_repos)}", "#5EEAD4", "#2DD4BF"),
            ("ACTIVE REPOS (90D)", f"{active_90d}/{len(project_repos)}", "#7DD3FC", "#38BDF8"),
            ("STACK LANGUAGES", f"{lang_count}", "#C4B5FD", "#818CF8"),
            ("TOTAL STARS", f"{total_stars}", "#FCD34D", "#F59E0B"),
        ]

    # Cap visual ring range so the gauge stays legible even with low recent push counts.
    ring_ratio = min(1.0, max(0.18, active_90d / max(1, len(project_repos))))
    circumference = 2 * 3.14159265 * 43
    dash_target = round(circumference * ring_ratio, 1)

    tile_coords = [(26, 54), (222, 54), (26, 128), (222, 128)]
    tile_classes = ["", " r2", " r3", " r4"]
    tiles_svg = []
    for (tx, ty), cls, (label, value, val_color, stroke_color) in zip(tile_coords, tile_classes, tiles):
        tiles_svg.append(
            f'<g transform="translate({tx} {ty})">'
            f'<rect class="stat-card{cls}" width="184" height="62" rx="12" fill="#0F1B30" stroke="{stroke_color}" stroke-opacity="0.7"/>'
            f'<text x="15" y="23" fill="#94A3B8" font-family="\'Cascadia Code\', Consolas, monospace" font-size="9.8" font-weight="600">{esc(label)}</text>'
            f'<text x="15" y="48" fill="{val_color}" font-size="24" font-weight="700">{esc(value)}</text>'
            f"</g>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="585" height="220" viewBox="0 0 585 220" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">Engineering Snapshot for {esc(USERNAME)}</title>
  <desc id="desc">Shipped public projects: {len(project_repos)}, active in last 90 days: {active_90d}, stars: {total_stars}, followers: {followers}.</desc>
  <defs>
    <linearGradient id="st-bg" x1="0" y1="0" x2="585" y2="220" gradientUnits="userSpaceOnUse">
      <stop stop-color="#080E1C"/><stop offset="1" stop-color="#0B1528"/>
    </linearGradient>
    <linearGradient id="st-accent" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#2DD4BF"/><stop offset="1" stop-color="#818CF8"/>
    </linearGradient>
  </defs>
  <style>
    .ring-arc {{ stroke-dasharray: {dash_target:.1f} {circumference:.1f}; animation: ringGlow 3.6s ease-in-out infinite; }}
    .dot-live {{ transform-box: fill-box; transform-origin: center; animation: pulse 2.4s ease-in-out infinite; }}
    .stat-card {{ animation: cardPulse 5s ease-in-out infinite; }}
    .r2 {{ animation-delay: -1.2s; }} .r3 {{ animation-delay: -2.4s; }} .r4 {{ animation-delay: -3.6s; }}
    @keyframes ringGlow {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.72; }} }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; transform: scale(1); }} 50% {{ opacity: 0.45; transform: scale(0.8); }} }}
    @keyframes cardPulse {{ 0%, 100% {{ stroke-opacity: 0.55; }} 50% {{ stroke-opacity: 1; }} }}
    @media (prefers-reduced-motion: reduce) {{ .ring-arc, .dot-live, .stat-card {{ animation: none !important; }} }}
  </style>
  <rect width="585" height="220" rx="18" fill="url(#st-bg)"/>
  <rect x="1" y="1" width="583" height="218" rx="17" stroke="#1E2E4A" stroke-width="1.4"/>
  <rect x="0" y="0" width="585" height="3" rx="1.5" fill="url(#st-accent)"/>

  <g font-family="'Segoe UI', -apple-system, Roboto, Helvetica, Arial, sans-serif">
    <circle class="dot-live" cx="28" cy="30" r="4" fill="#4ADE80"/>
    <text x="41" y="34" fill="#5EEAD4" font-family="'Cascadia Code', Consolas, monospace" font-size="11.2" font-weight="600" letter-spacing="1.4">ENGINEERING SNAPSHOT</text>
    <text x="559" y="34" text-anchor="end" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">UPDATED {esc(updated)}</text>

    {"".join(tiles_svg)}

    <!-- 90-day active repo ring (right) -->
    <g transform="translate(495 120)">
      <circle cx="0" cy="0" r="43" stroke="#1E2E4A" stroke-width="8" fill="none"/>
      <circle class="ring-arc" cx="0" cy="0" r="43" stroke="url(#st-accent)" stroke-width="8" stroke-linecap="round" fill="none"
              transform="rotate(-90)" stroke-dasharray="{dash_target:.1f} {circumference:.1f}"/>
      <text x="0" y="3" text-anchor="middle" fill="#F8FAFC" font-size="19" font-weight="700">{round(ring_ratio * 100)}%</text>
      <text x="0" y="19" text-anchor="middle" fill="#94A3B8" font-family="'Cascadia Code', Consolas, monospace" font-size="9">ACTIVE 90D</text>
      <text x="0" y="72" text-anchor="middle" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="9.5">★ {total_stars} · {followers} followers</text>
    </g>
  </g>
</svg>
"""


def build_languages_svg(lang_totals: dict[str, int]) -> str:
    """Render top 6 languages across project repos (excluding profile automation scripts)."""
    sorted_langs = sorted(lang_totals.items(), key=lambda kv: kv[1], reverse=True)
    grand_total = max(1, sum(v for _, v in sorted_langs))
    top = sorted_langs[:6]
    other_langs = sorted_langs[6:]
    other_bytes = sum(v for _, v in other_langs)
    other_pct = (other_bytes / grand_total) * 100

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
        y = 76 + row * 38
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
            f'<text x="26" y="203" fill="#64748B" font-family="\'Cascadia Code\', Consolas, monospace" font-size="9.8">'
            f"+ {len(other_langs)} other ({other_pct:.1f}%): {esc(preview_names)}"
            f"</text>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="585" height="220" viewBox="0 0 585 220" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">Top Languages Across Project Repositories</title>
  <desc id="desc">Language share by repository byte counts across public software project repositories.</desc>
  <defs>
    <linearGradient id="lg-bg" x1="0" y1="0" x2="585" y2="220" gradientUnits="userSpaceOnUse">
      <stop stop-color="#080E1C"/><stop offset="1" stop-color="#0B1528"/>
    </linearGradient>
    <linearGradient id="lg-accent" x1="0" y1="0" x2="585" y2="0" gradientUnits="userSpaceOnUse">
      <stop stop-color="#38BDF8"/><stop offset="1" stop-color="#A78BFA"/>
    </linearGradient>
    <clipPath id="stack-clip"><rect x="26" y="50" width="533" height="10" rx="5"/></clipPath>
  </defs>
  <style>
    .lang-bar {{ animation: barBreath 4s ease-in-out infinite; }}
    @keyframes barBreath {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.72; }} }}
    @media (prefers-reduced-motion: reduce) {{ .lang-bar {{ animation: none !important; }} }}
  </style>
  <rect width="585" height="220" rx="18" fill="url(#lg-bg)"/>
  <rect x="1" y="1" width="583" height="218" rx="17" stroke="#1E2E4A" stroke-width="1.4"/>
  <rect x="0" y="0" width="585" height="3" rx="1.5" fill="url(#lg-accent)"/>

  <g font-family="'Segoe UI', -apple-system, Roboto, Helvetica, Arial, sans-serif">
    <text x="26" y="34" fill="#7DD3FC" font-family="'Cascadia Code', Consolas, monospace" font-size="11.2" font-weight="600" letter-spacing="1.4">LANGUAGE MIX (APP REPOS)</text>
    <text x="559" y="34" text-anchor="end" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">PROJECT BYTES · LIVE API</text>
    <rect x="26" y="50" width="533" height="10" rx="5" fill="#182640"/>
    <g clip-path="url(#stack-clip)">{"".join(segments)}</g>
    {"".join(rows_svg)}
    {other_caption}
  </g>
</svg>
"""


def build_recent_shipped_svg(project_repos: list[dict], updated: str) -> str:
    """Render a live 3x2 Bento board of the 6 most recently pushed project repos."""
    active = [r for r in project_repos if not r.get("archived")]
    active.sort(key=lambda r: r.get("pushed_at", ""), reverse=True)
    recent = active[:6]
    now = datetime.now(timezone.utc)

    cards = []
    for idx, repo in enumerate(recent):
        col = idx % 3
        row = idx // 3
        x = 28 + col * 388
        y = 58 + row * 90
        name = repo.get("name", "")
        lang = repo.get("language") or "Code"
        color = LANG_COLORS.get(lang, "#5EEAD4")
        raw_desc = (repo.get("description") or "").strip() or FALLBACK_DESCRIPTIONS.get(name) or f"{lang} project repository"
        desc = truncate(raw_desc, 48)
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

        is_live = name in VERIFIED_LIVE_REPOS or bool((repo.get("homepage") or "").strip())
        badge = ""
        if is_live:
            badge = (
                '<rect x="308" y="13" width="44" height="17" rx="8.5" fill="#0F2D2B" stroke="#2DD4BF"/>'
                '<text x="330" y="24.5" text-anchor="middle" fill="#5EEAD4" font-family="\'Cascadia Code\', Consolas, monospace" font-size="8.6" font-weight="700">LIVE</text>'
            )
        else:
            badge = (
                f'<text x="352" y="25" text-anchor="end" fill="#94A3B8" font-family="\'Cascadia Code\', Consolas, monospace" font-size="10">{esc(lang)}</text>'
            )

        cards.append(
            f'<g transform="translate({x} {y})">'
            f'<rect width="368" height="78" rx="12" fill="#0F1B30" stroke="#223552"/>'
            f'<circle cx="18" cy="22" r="4" fill="{color}"/>'
            f'<text x="30" y="26" fill="#F8FAFC" font-size="13.5" font-weight="700">{esc(name[:24])}</text>'
            f"{badge}"
            f'<text x="18" y="45" fill="#94A3B8" font-size="11">{esc(desc)}</text>'
            f'<text x="18" y="61" fill="#64748B" font-family="\'Cascadia Code\', Consolas, monospace" font-size="9.6">{esc(lang)} · pushed {esc(pushed_label)} ({esc(recency_label)})</text>'
            f'<rect x="18" y="68" width="332" height="3.5" rx="1.75" fill="#1A2942"/>'
            f'<rect class="pulse-bar" style="animation-delay:{delay}" x="18" y="68" width="{bar_w:.1f}" height="3.5" rx="1.75" fill="{color}"/>'
            f"</g>"
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="252" viewBox="0 0 1200 252" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">Recently Shipped Repositories</title>
  <desc id="desc">Live grid of the 6 most recently pushed public project repositories for {esc(USERNAME)}.</desc>
  <defs>
    <linearGradient id="rs-bg" x1="0" y1="0" x2="1200" y2="252" gradientUnits="userSpaceOnUse">
      <stop stop-color="#080E1C"/><stop offset="1" stop-color="#0B1528"/>
    </linearGradient>
    <linearGradient id="rs-line" x1="0" y1="0" x2="1200" y2="0" gradientUnits="userSpaceOnUse">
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
  <rect width="1200" height="252" rx="18" fill="url(#rs-bg)"/>
  <rect x="1" y="1" width="1198" height="250" rx="17" stroke="#1E2E4A" stroke-width="1.4"/>
  <rect x="0" y="0" width="1200" height="3" rx="1.5" fill="url(#rs-line)"/>
  <g font-family="'Segoe UI', -apple-system, Roboto, Helvetica, Arial, sans-serif">
    <circle class="live-ind" cx="34" cy="31" r="4" fill="#2DD4BF"/>
    <text x="48" y="35" fill="#5EEAD4" font-family="'Cascadia Code', Consolas, monospace" font-size="11.2" font-weight="600" letter-spacing="1.4">RECENTLY SHIPPED REPOSITORIES</text>
    <text x="1172" y="35" text-anchor="end" fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">AUTO-SYNCED FROM GITHUB API · {esc(updated)}</text>
    {"".join(cards)}
  </g>
</svg>
"""


def build_heatmap_svg(calendar: dict, updated: str) -> str:
    """Render a 52-week contribution wave heatmap with honest consistency metrics."""
    weeks = calendar.get("weeks", [])[-52:]
    total = int(calendar.get("totalContributions", 0))
    current_streak, longest_streak, active_days, peak_count, peak_label = compute_streaks(weeks)
    weekly_avg = total / max(1, len(weeks))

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

    # Avoid highlighting a "0d" streak on rest days; surface weekly velocity instead.
    if current_streak > 0:
        metrics_svg = (
            f'<text x="0" y="12" fill="#94A3B8">ACTIVE STREAK <tspan fill="#5EEAD4" font-weight="700">{current_streak}d</tspan></text>'
            f'<text x="175" y="12" fill="#94A3B8">LONGEST <tspan fill="#7DD3FC" font-weight="700">{longest_streak}d</tspan></text>'
            f'<text x="310" y="12" fill="#94A3B8">ACTIVE DAYS <tspan fill="#C4B5FD" font-weight="700">{active_days}</tspan></text>'
            f'<text x="470" y="12" fill="#94A3B8">PEAK DAY <tspan fill="#FCD34D" font-weight="700">{peak_count} ({esc(peak_label)})</tspan></text>'
        )
    else:
        metrics_svg = (
            f'<text x="0" y="12" fill="#94A3B8">ACTIVE DAYS <tspan fill="#5EEAD4" font-weight="700">{active_days}</tspan></text>'
            f'<text x="155" y="12" fill="#94A3B8">LONGEST STREAK <tspan fill="#7DD3FC" font-weight="700">{longest_streak}d</tspan></text>'
            f'<text x="335" y="12" fill="#94A3B8">WEEKLY AVG <tspan fill="#C4B5FD" font-weight="700">{weekly_avg:.1f}/wk</tspan></text>'
            f'<text x="510" y="12" fill="#94A3B8">PEAK DAY <tspan fill="#FCD34D" font-weight="700">{peak_count} ({esc(peak_label)})</tspan></text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="270" viewBox="0 0 1200 270" fill="none" role="img" aria-labelledby="title desc">
  <title id="title">Contribution Activity Heatmap</title>
  <desc id="desc">{total} GitHub contributions across the last 52 weeks for {esc(USERNAME)}. Active days: {active_days}, longest streak: {longest_streak} days.</desc>
  <defs>
    <linearGradient id="hm-bg" x1="0" y1="0" x2="1200" y2="270" gradientUnits="userSpaceOnUse">
      <stop stop-color="#080E1C"/><stop offset="1" stop-color="#0B1528"/>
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
    <text x="32" y="36" fill="#5EEAD4" font-family="'Cascadia Code', Consolas, monospace" font-size="11.2" font-weight="600" letter-spacing="1.4">CONTRIBUTION WAVE · 52 WEEKS</text>
    <text x="1168" y="36" text-anchor="end" fill="#E2E8F0" font-family="'Cascadia Code', Consolas, monospace" font-size="12" font-weight="600">{total:,} contributions · updated {esc(updated)}</text>
    <g fill="#64748B" font-family="'Cascadia Code', Consolas, monospace" font-size="10">
      {"".join(month_labels)}
      <text x="32" y="106">Mon</text>
      <text x="32" y="146">Wed</text>
      <text x="32" y="186">Fri</text>
    </g>
    {"".join(cells)}
    <rect class="scan-bar" x="80" y="72" width="56" height="148" rx="8" fill="url(#scan-grad)"/>

    <g transform="translate(80 232)" font-family="'Cascadia Code', Consolas, monospace" font-size="10.5">
      {metrics_svg}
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


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    user = api_get(f"https://api.github.com/users/{USERNAME}")
    repos = api_get(f"https://api.github.com/users/{USERNAME}/repos?per_page=100&sort=pushed")

    # Exclude forks and the profile meta-repo so stats reflect actual software projects.
    project_repos = [
        r for r in repos if not r.get("fork") and r.get("name", "").lower() != USERNAME.lower()
    ]

    lang_totals: dict[str, int] = {}
    for repo in project_repos:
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

    (OUT_DIR / "github-stats.svg").write_text(
        build_stats_svg(user, project_repos, len(lang_totals), calendar, updated),
        encoding="utf-8",
    )
    (OUT_DIR / "languages.svg").write_text(build_languages_svg(lang_totals), encoding="utf-8")
    (OUT_DIR / "recent-shipped.svg").write_text(
        build_recent_shipped_svg(project_repos, updated),
        encoding="utf-8",
    )

    heatmap_path = OUT_DIR / "activity-pulse.svg"
    if calendar:
        heatmap_path.write_text(build_heatmap_svg(calendar, updated), encoding="utf-8")
    elif not heatmap_path.is_file():
        # Fallback only if no GraphQL-generated heatmap exists yet (avoids clobbering CI heatmap locally).
        heatmap_path.write_text(build_recent_shipped_svg(project_repos, updated), encoding="utf-8")
    else:
        print("INFO: Preserving existing GraphQL heatmap in activity-pulse.svg (no local GITHUB_TOKEN).")

    print(
        f"Generated live SVGs in {OUT_DIR} for @{USERNAME} "
        f"(projects={len(project_repos)}, languages={len(lang_totals)}, graphql={bool(calendar)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
