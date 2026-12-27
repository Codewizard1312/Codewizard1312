import datetime as dt
import html
import json
import os
import pathlib
import urllib.error
import urllib.request

USERNAME = os.environ.get("GH_USERNAME", "Codewizard1312")
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
OUT_DIR = pathlib.Path(__file__).resolve().parent.parent / "assets"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def gh_get(path: str):
    url = f"https://api.github.com{path}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "profile-metrics-generator",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (409, 404):  # empty repo or missing
            return []
        raise


def get_all_repos(user: str):
    repos = []
    page = 1
    while True:
        batch = gh_get(f"/users/{user}/repos?per_page=100&page={page}")
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def get_month_buckets(now: dt.datetime, count: int = 12):
    # Inclusive rolling 12 months ending with current month
    y, m = now.year, now.month
    buckets = []
    for _ in range(count):
        buckets.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    buckets.reverse()
    return buckets


def collect_metrics():
    now = dt.datetime.now(dt.timezone.utc)
    user = gh_get(f"/users/{USERNAME}")
    repos = get_all_repos(USERNAME)
    owned = [r for r in repos if not r.get("fork")]

    total_stars = sum(int(r.get("stargazers_count", 0)) for r in owned)
    total_forks = sum(int(r.get("forks_count", 0)) for r in owned)
    total_issues = sum(int(r.get("open_issues_count", 0)) for r in owned)
    created = user.get("created_at", "")[:10]
    created_label = created
    if created:
        d = dt.date.fromisoformat(created)
        created_label = d.strftime("%b %Y")

    lang_totals: dict[str, int] = {}
    buckets = get_month_buckets(now, 12)
    bucket_counts = {b: 0 for b in buckets}
    since_dt = dt.datetime(buckets[0][0], buckets[0][1], 1, tzinfo=dt.timezone.utc)
    since_iso = since_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    commits_12m = 0

    for r in owned:
        name = r["name"]
        langs = gh_get(f"/repos/{USERNAME}/{name}/languages")
        if isinstance(langs, dict):
            for k, v in langs.items():
                lang_totals[k] = lang_totals.get(k, 0) + int(v)

        commits = gh_get(f"/repos/{USERNAME}/{name}/commits?per_page=100&since={since_iso}")
        if isinstance(commits, list):
            for c in commits:
                date_str = ((c.get("commit") or {}).get("author") or {}).get("date", "")
                if len(date_str) >= 7:
                    cy, cm = int(date_str[:4]), int(date_str[5:7])
                    if (cy, cm) in bucket_counts:
                        bucket_counts[(cy, cm)] += 1
                        commits_12m += 1

    sorted_langs = sorted(lang_totals.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "username": USERNAME,
        "public_repos": int(user.get("public_repos", len(repos))),
        "owned_repos": len(owned),
        "stars": total_stars,
        "forks": total_forks,
        "issues": total_issues,
        "commits_12m": commits_12m,
        "created_label": created_label,
        "langs": sorted_langs,
        "buckets": [(y, m, bucket_counts[(y, m)]) for (y, m) in buckets],
        "updated_at": now.strftime("%Y-%m-%d"),
    }


def render_stats_card(m: dict) -> str:
    rows = [
        ("Public Repos", f"{m['public_repos']} ({m['owned_repos']} owned)"),
        ("Commits (12m, public)", str(m["commits_12m"])),
        ("Total Stars", str(m["stars"])),
        ("Total Forks", str(m["forks"])),
        ("Open Issues", str(m["issues"])),
        ("Member Since", m["created_label"]),
    ]
    rows_svg = []
    y = 74
    for label, val in rows:
        rows_svg.append(
            f'<text x="28" y="{y}" class="mono" font-size="11.5" fill="#A3A3A3">{html.escape(label)}</text>'
            f'<text x="412" y="{y}" text-anchor="end" class="mono" font-size="12" font-weight="700" fill="#FFFFFF">{html.escape(val)}</text>'
        )
        y += 22

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 212" width="440" height="212" role="img" aria-label="GitHub Stats for {html.escape(m['username'])}">
  <defs>
    <linearGradient id="stBeam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#262626"/>
      <stop offset="50%" stop-color="#FFFFFF"/>
      <stop offset="100%" stop-color="#262626"/>
    </linearGradient>
    <style>
      .mono {{ font-family: ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace; }}
    </style>
  </defs>
  <rect x="1.5" y="1.5" width="437" height="209" rx="14" fill="#0B0B0B" stroke="#2E2E2E" stroke-width="1.2"/>
  <rect x="1.5" y="1.5" width="437" height="2" rx="1" fill="url(#stBeam)" opacity="0.75"/>
  <text x="28" y="34" class="mono" font-size="11.5" font-weight="700" fill="#FFFFFF" letter-spacing="1.2">GITHUB STATS</text>
  <text x="412" y="34" text-anchor="end" class="mono" font-size="10" fill="#737373">@{html.escape(m['username'])}</text>
  <line x1="28" y1="48" x2="412" y2="48" stroke="#222222" stroke-width="1"/>
  {"".join(rows_svg)}
  <line x1="28" y1="194" x2="412" y2="194" stroke="#1A1A1A" stroke-width="1"/>
</svg>
'''


def render_top_langs(m: dict) -> str:
    shades = ["#FFFFFF", "#D4D4D4", "#A3A3A3", "#737373", "#525252", "#3A3A3A"]
    total = sum(v for _, v in m["langs"]) or 1
    top = m["langs"][:5]
    other_bytes = sum(v for _, v in m["langs"][5:])
    if other_bytes > 0:
        top.append(("Other", other_bytes))

    # Stacked monochrome bar (x=28, width=384, height=12)
    bar_x = 28.0
    bar_w = 384.0
    bar_svg = []
    cur = bar_x
    for i, (_, val) in enumerate(top):
        seg_w = (val / total) * bar_w
        if i == len(top) - 1:
            seg_w = (bar_x + bar_w) - cur
        bar_svg.append(
            f'<rect x="{cur:.2f}" y="66" width="{max(seg_w, 0.5):.2f}" height="12" fill="{shades[i % len(shades)]}"/>'
        )
        cur += seg_w

    # 2-column legend
    legend_svg = []
    for i, (lang, val) in enumerate(top):
        pct = (val / total) * 100.0
        col = i % 2
        row = i // 2
        lx = 28 + col * 198
        ly = 108 + row * 28
        color = shades[i % len(shades)]
        legend_svg.append(
            f'<rect x="{lx}" y="{ly - 9}" width="10" height="10" rx="2.5" fill="{color}"/>'
            f'<text x="{lx + 18}" y="{ly}" class="mono" font-size="11" fill="#E5E5E5">{html.escape(lang)}</text>'
            f'<text x="{lx + 184}" y="{ly}" text-anchor="end" class="mono" font-size="11" font-weight="600" fill="#A3A3A3">{pct:.1f}%</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 212" width="440" height="212" role="img" aria-label="Top Languages for {html.escape(m['username'])}">
  <defs>
    <clipPath id="langBarClip">
      <rect x="28" y="66" width="384" height="12" rx="6"/>
    </clipPath>
    <linearGradient id="lgBeam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#262626"/>
      <stop offset="50%" stop-color="#FFFFFF"/>
      <stop offset="100%" stop-color="#262626"/>
    </linearGradient>
    <style>
      .mono {{ font-family: ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace; }}
    </style>
  </defs>
  <rect x="1.5" y="1.5" width="437" height="209" rx="14" fill="#0B0B0B" stroke="#2E2E2E" stroke-width="1.2"/>
  <rect x="1.5" y="1.5" width="437" height="2" rx="1" fill="url(#lgBeam)" opacity="0.75"/>
  <text x="28" y="34" class="mono" font-size="11.5" font-weight="700" fill="#FFFFFF" letter-spacing="1.2">TOP LANGUAGES</text>
  <text x="412" y="34" text-anchor="end" class="mono" font-size="10" fill="#737373">by repo bytes</text>
  <line x1="28" y1="48" x2="412" y2="48" stroke="#222222" stroke-width="1"/>
  <g clip-path="url(#langBarClip)">
    {"".join(bar_svg)}
  </g>
  {"".join(legend_svg)}
  <text x="28" y="196" class="mono" font-size="9.5" fill="#525252">owned public repos · updated {html.escape(m['updated_at'])}</text>
</svg>
'''


def render_activity_graph(m: dict) -> str:
    buckets = m["buckets"]
    month_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    counts = [c for _, _, c in buckets]
    max_val = max(counts) if counts else 1
    if max_val <= 0:
        max_val = 1

    # Chart bounds
    x0, x1 = 56.0, 856.0
    y0, y1 = 68.0, 178.0
    chart_w = x1 - x0
    chart_h = y1 - y0
    step = chart_w / max(len(buckets) - 1, 1)

    pts = []
    dots_svg = []
    labels_svg = []
    for i, (y, mo, cnt) in enumerate(buckets):
        px = x0 + i * step
        py = y1 - (cnt / max_val) * chart_h
        pts.append((px, py))
        label = f"{month_names[mo]}"
        labels_svg.append(
            f'<text x="{px:.1f}" y="200" text-anchor="middle" class="mono" font-size="10" fill="#737373">{label}</text>'
        )
        if cnt > 0:
            dots_svg.append(
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.6" fill="#FFFFFF" stroke="#0B0B0B" stroke-width="1.4"/>'
                f'<text x="{px:.1f}" y="{max(py - 9, 58):.1f}" text-anchor="middle" class="mono" font-size="9.5" fill="#D4D4D4">{cnt}</text>'
            )
        else:
            dots_svg.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.2" fill="#525252"/>')

    line_d = "M " + " L ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
    area_d = f"{line_d} L {x1:.1f},{y1:.1f} L {x0:.1f},{y1:.1f} Z"

    # Y-axis grid ticks
    mid_val = max_val // 2
    y_mid = y1 - (mid_val / max_val) * chart_h if max_val > 0 else (y0 + y1) / 2
    grid_svg = (
        f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y0}" stroke="#1F1F1F" stroke-width="1" stroke-dasharray="3 4"/>'
        f'<text x="{x0 - 10}" y="{y0 + 3}" text-anchor="end" class="mono" font-size="9.5" fill="#525252">{max_val}</text>'
        f'<line x1="{x0}" y1="{y_mid:.1f}" x2="{x1}" y2="{y_mid:.1f}" stroke="#1F1F1F" stroke-width="1" stroke-dasharray="3 4"/>'
        f'<text x="{x0 - 10}" y="{y_mid + 3:.1f}" text-anchor="end" class="mono" font-size="9.5" fill="#525252">{mid_val}</text>'
        f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="#2A2A2A" stroke-width="1"/>'
        f'<text x="{x0 - 10}" y="{y1 + 3}" text-anchor="end" class="mono" font-size="9.5" fill="#525252">0</text>'
    )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 228" width="900" height="228" role="img" aria-label="Contribution Activity Graph for {html.escape(m['username'])}">
  <defs>
    <linearGradient id="actBeam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#262626"/>
      <stop offset="50%" stop-color="#FFFFFF"/>
      <stop offset="100%" stop-color="#262626"/>
    </linearGradient>
    <linearGradient id="actArea" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.26"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.01"/>
    </linearGradient>
    <style>
      .mono {{ font-family: ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace; }}
    </style>
  </defs>
  <rect x="1.5" y="1.5" width="897" height="225" rx="14" fill="#0B0B0B" stroke="#2E2E2E" stroke-width="1.2"/>
  <rect x="1.5" y="1.5" width="897" height="2" rx="1" fill="url(#actBeam)" opacity="0.75"/>
  <text x="32" y="34" class="mono" font-size="11.5" font-weight="700" fill="#FFFFFF" letter-spacing="1.2">CONTRIBUTION ACTIVITY</text>
  <text x="868" y="34" text-anchor="end" class="mono" font-size="10.5" fill="#A3A3A3">{m['commits_12m']} commits in last 12 months (public repos)</text>
  <line x1="32" y1="48" x2="868" y2="48" stroke="#222222" stroke-width="1"/>
  {grid_svg}
  <path d="{area_d}" fill="url(#actArea)"/>
  <path d="{line_d}" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>
  {"".join(dots_svg)}
  {"".join(labels_svg)}
  <text x="868" y="216" text-anchor="end" class="mono" font-size="9" fill="#525252">auto-updated via GitHub Actions · {html.escape(m['updated_at'])}</text>
</svg>
'''


def main():
    metrics = collect_metrics()
    (OUT_DIR / "stats-card.svg").write_text(render_stats_card(metrics), encoding="utf-8")
    (OUT_DIR / "top-langs.svg").write_text(render_top_langs(metrics), encoding="utf-8")
    (OUT_DIR / "activity-graph.svg").write_text(render_activity_graph(metrics), encoding="utf-8")
    print(f"Generated analytics SVGs for {USERNAME}: {metrics['commits_12m']} commits (12m), {metrics['public_repos']} public repos, {len(metrics['langs'])} languages.")


if __name__ == "__main__":
    main()