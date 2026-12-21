#!/usr/bin/env python3
"""
generate_spec_card.py
Generates assets/spec-card-light.svg and assets/spec-card-dark.svg

Concept: a Rust compiler diagnostic output rendered as a terminal window.
The "errors" and "warnings" are Aditya's bio, stack, and projects - written
as if `cargo check` is analyzing him as source code.

Usage:
    python scripts/generate_spec_card.py [username] [--demo]

Username resolution order:
    1. First positional CLI argument
    2. GITHUB_REPOSITORY_OWNER env var
    3. git config --get remote.origin.url (HTTPS or SSH)

Standard library only. Python 3.11+.
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from xml.sax.saxutils import escape

ASSETS_DIR = os.path.join(os.path.dirname(__file__), "..", "assets")

DEMO_DATA = {
    "login": "kharataditya",
    "name": "Aditya Kharat",
    "public_repos": 13,
    "followers": 1,
    "total_stars": 1,
    "last_push": "Dec 2025",
    "languages": {
        "Rust": 32,
        "Python": 28,
        "TypeScript": 22,
        "JavaScript": 11,
        "Other": 7,
    },
}

# ---------------------------------------------------------------------------
# Username resolution
# ---------------------------------------------------------------------------

def resolve_username(argv: list[str]) -> str:
    for arg in argv[1:]:
        if not arg.startswith("--"):
            return arg.strip()
    env_owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "").strip()
    if env_owner:
        return env_owner
    try:
        result = subprocess.run(
            ["git", "config", "--get", "remote.origin.url"],
            capture_output=True, text=True, timeout=5,
        )
        url = result.stdout.strip()
        if url:
            if url.startswith("https://"):
                parts = url.rstrip("/").rstrip(".git").split("/")
                if len(parts) >= 2:
                    return parts[-2]
            elif "@" in url and ":" in url:
                path = url.split(":", 1)[1].lstrip("/")
                owner = path.split("/")[0]
                if owner:
                    return owner
    except Exception:
        pass
    raise SystemExit(
        "ERROR: Could not resolve GitHub username.\n"
        "Pass it as a CLI argument:  python scripts/generate_spec_card.py <username>\n"
        "Or set GITHUB_REPOSITORY_OWNER, or ensure git remote.origin.url is configured."
    )

# ---------------------------------------------------------------------------
# GitHub API
# ---------------------------------------------------------------------------

def _build_request(url: str, token: str | None) -> Request:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "spec-card-gen/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return Request(url, headers=headers)

def api_get(url: str, token: str | None) -> dict | list:
    req = _build_request(url, token)
    with urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())

def fetch_repos(username: str, token: str | None) -> list[dict]:
    repos: list[dict] = []
    page = 1
    while True:
        url = (
            f"https://api.github.com/users/{username}/repos"
            f"?per_page=100&type=owner&page={page}"
        )
        page_data = api_get(url, token)
        if not page_data:
            break
        repos.extend(page_data)
        if len(page_data) < 100:
            break
        page += 1
    return repos

def fetch_languages(username: str, repos: list[dict], token: str | None) -> dict[str, int]:
    candidates = sorted(
        [r for r in repos if not r.get("fork", True)],
        key=lambda r: r.get("pushed_at") or "",
        reverse=True,
    )[:25]
    totals: dict[str, int] = {}
    for repo in candidates:
        try:
            url = f"https://api.github.com/repos/{username}/{repo['name']}/languages"
            data = api_get(url, token)
            for lang, b in data.items():
                totals[lang] = totals.get(lang, 0) + b
        except Exception:
            lang = repo.get("language")
            if lang:
                totals[lang] = totals.get(lang, 0) + 1
    return totals

def fetch_github_data(username: str) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    user = api_get(f"https://api.github.com/users/{username}", token)
    repos = fetch_repos(username, token)
    non_forks = [r for r in repos if not r.get("fork", True)]
    total_stars = sum(r.get("stargazers_count", 0) for r in non_forks)
    push_dates = [r["pushed_at"] for r in non_forks if r.get("pushed_at")]
    last_push = "N/A"
    if push_dates:
        latest = max(push_dates)
        try:
            dt = datetime.strptime(latest, "%Y-%m-%dT%H:%M:%SZ")
            last_push = dt.strftime("%b %Y")
        except ValueError:
            last_push = latest[:7]
    raw_langs = fetch_languages(username, repos, token)
    total_bytes = sum(raw_langs.values()) or 1
    sorted_langs = sorted(raw_langs.items(), key=lambda x: x[1], reverse=True)
    top4 = sorted_langs[:4]
    other_bytes = total_bytes - sum(b for _, b in top4)
    lang_pcts: dict[str, int] = {}
    for lang, b in top4:
        lang_pcts[lang] = round(b / total_bytes * 100)
    if other_bytes > 0:
        lang_pcts["Other"] = 100 - sum(lang_pcts.values())
    return {
        "login": user.get("login", username),
        "name": user.get("name") or username,
        "public_repos": user.get("public_repos", len(non_forks)),
        "followers": user.get("followers", 0),
        "total_stars": total_stars,
        "last_push": last_push,
        "languages": lang_pcts,
    }

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def fmt_num(n: int) -> str:
    if n >= 1000:
        v = f"{n / 1000:.1f}k"
        return v.replace(".0k", "k")
    return str(n)

def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")

# ---------------------------------------------------------------------------
# SVG: Rust compiler diagnostic terminal card
# ---------------------------------------------------------------------------
#
# Layout (880 x 420):
#
#  [terminal chrome bar with 3 dots + "cargo check -- aadiii-void"]
#  Compiling aditya-kharat v0.0.0 (github.com/aadiii-void)
#
#  error[E0282]: cannot infer enough context          <-- "who am I"
#    --> src/identity.rs:1:1
#     |
#   1 | let developer = /* ??? */;
#     | ^^^^^^^^^^^^^^^^^^^^^^^^^^^ type annotation required
#     = note: IIIT Bhopal '29 · DeFi · AI Safety · Full-Stack
#     = help: consider: Aditya Kharat <aadiii.void@github>
#
#  warning[W0001]: unused potential detected          <-- stack
#    --> src/stack.rs:3:5
#     |
#   3 |   protocols: Rust, Anchor, Solidity, Foundry, Slither,
#   4 |   ai_data:   Python, PyTorch, DuckDB, Dagster, FinBERT,
#   5 |   product:   TypeScript, Next.js, Flutter, Supabase, C++,
#     | ^^^^^^^^^ `shipped` variant has side-effects: PredictEx · Nearby
#     = note: 18 public crates · 87 stars · 42 followers
#
#  note: for further research, see `Covert Code Sabotage Monitoring`
#
#  [lang bar]  Rust 32% Python 28% TypeScript 22% Solidity 11% ...
#
#  error: could not compile `aditya-kharat`         <-- punch line
#  (probably debugging)                             18:04  2025-01-21
#
# ---------------------------------------------------------------------------

MONO = "ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,'Liberation Mono',monospace"

# Squiggly underline path for a given width starting at (x, y)
def squiggly(x: int, y: int, width: int, color: str) -> str:
    # Simple zigzag path: up 2, down 2, repeat every 4px
    pts = [f"M{x},{y}"]
    cx = x
    up = True
    while cx < x + width:
        nx = min(cx + 4, x + width)
        ny = y - 2 if up else y + 2
        pts.append(f"Q{cx + 2},{ny} {nx},{y}")
        cx = nx
        up = not up
    return (
        f'<path d="{" ".join(pts)}" fill="none" stroke="{color}" '
        f'stroke-width="1.5" stroke-linecap="round"/>'
    )

def lang_bar(languages: dict[str, int], x: int, y: int, width: int,
             colors: list[str], label_color: str) -> str:
    parts = []
    cursor = x
    items = list(languages.items())
    total_pct = sum(p for _, p in items)

    # Bar segments
    for i, (lang, pct) in enumerate(items):
        seg_w = round(pct / (total_pct or 1) * width)
        c = colors[i % len(colors)]
        rx_left  = "2" if i == 0 else "0"
        rx_right = "2" if i == len(items) - 1 else "0"
        # Use a clipPath trick: draw full-rx rect, overlap hides inner corners
        parts.append(
            f'<rect x="{cursor}" y="{y}" width="{seg_w}" height="6" fill="{c}"/>'
        )
        cursor += seg_w

    # Round the two outer ends cleanly
    parts.append(
        f'<rect x="{x}" y="{y}" width="4" height="6" rx="2" fill="{colors[0]}"/>'
    )
    if items:
        last_x = x + sum(round(p / (total_pct or 1) * width) for _, p in items) - 4
        last_c = colors[min(len(items) - 1, len(colors) - 1)]
        parts.append(
            f'<rect x="{last_x}" y="{y}" width="4" height="6" rx="2" fill="{last_c}"/>'
        )

    # Legend
    lx = x
    for i, (lang, pct) in enumerate(items):
        c = colors[i % len(colors)]
        label = f"{lang} {pct}%"
        parts.append(
            f'<rect x="{lx}" y="{y + 12}" width="8" height="8" rx="2" fill="{c}"/>'
            f'<text x="{lx + 12}" y="{y + 20}" font-family="{MONO}" '
            f'font-size="10" fill="{label_color}">{escape(label)}</text>'
        )
        lx += 12 + len(label) * 6 + 12

    return "\n".join(parts)


def build_svg(data: dict, theme: str) -> str:
    is_light = theme == "light"

    # Palette
    if is_light:
        bg          = "#1C1C1E"       # near-black terminal bg (same in both themes,
        chrome_bg   = "#2C2C2E"       # the terminal IS always dark)
        chrome_txt  = "#8E8E93"
        dot1        = "#FF5F57"
        dot2        = "#FFBD2E"
        dot3        = "#28C840"
        # text roles
        t_error     = "#FF6B6B"       # bright red
        t_warn      = "#FFD93D"       # amber
        t_note      = "#6BCB77"       # green
        t_help      = "#74B9FF"       # blue
        t_arrow     = "#74B9FF"       # --> gutter arrow
        t_gutter    = "#555558"       # line numbers
        t_pipe      = "#555558"       # | gutter char
        t_code      = "#E2E8F0"       # source line text
        t_underline = "#FF6B6B"       # squiggly
        t_muted     = "#636366"
        t_white     = "#F2F2F7"
        t_dim       = "#8E8E93"
        # lang bar
        lang_colors = ["#FF9F0A", "#0A84FF", "#30D158", "#BF5AF2", "#636366"]
        lang_label  = "#8E8E93"
    else:
        # Warmer dark terminal (looks like a different terminal theme, not a palette flip)
        bg          = "#1A1A2E"
        chrome_bg   = "#16213E"
        chrome_txt  = "#7C8DB0"
        dot1        = "#FF5F57"
        dot2        = "#FFBD2E"
        dot3        = "#28C840"
        t_error     = "#F38BA8"
        t_warn      = "#F9E2AF"
        t_note      = "#A6E3A1"
        t_help      = "#89DCEB"
        t_arrow     = "#89B4FA"
        t_gutter    = "#45475A"
        t_pipe      = "#45475A"
        t_code      = "#CDD6F4"
        t_underline = "#F38BA8"
        t_muted     = "#585B70"
        t_white     = "#CDD6F4"
        t_dim       = "#7C8DB0"
        lang_colors = ["#FAB387", "#89B4FA", "#A6E3A1", "#CBA6F7", "#585B70"]
        lang_label  = "#7C8DB0"

    W, H = 880, 460
    today = now_utc()
    stars = fmt_num(data["total_stars"])
    repos = fmt_num(data["public_repos"])
    followers = fmt_num(data["followers"])
    last_push = escape(data["last_push"])

    # Build lang bar SVG fragment
    lbar = lang_bar(
        data["languages"], x=56, y=378, width=760,
        colors=lang_colors, label_color=lang_label,
    )

    # Squiggly underlines (pre-computed positions)
    sq1 = squiggly(56, 185, 300, t_underline)   # under "cannot infer enough context"
    sq2 = squiggly(56, 265, 272, t_warn)         # under "unused potential detected"

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg"
  viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img"
  aria-label="Aditya Kharat GitHub profile - cargo check output">

  <defs>
    <clipPath id="card">
      <rect width="{W}" height="{H}" rx="12" ry="12"/>
    </clipPath>
    <!-- subtle scanline texture via pattern -->
    <pattern id="scan" x="0" y="0" width="1" height="3" patternUnits="userSpaceOnUse">
      <rect width="1" height="1" fill="#000000" fill-opacity="0.04"/>
    </pattern>
  </defs>

  <!-- ── CARD SHELL ── -->
  <g clip-path="url(#card)">

    <!-- Background -->
    <rect width="{W}" height="{H}" fill="{bg}"/>
    <!-- scanlines (very subtle) -->
    <rect width="{W}" height="{H}" fill="url(#scan)"/>

    <!-- ── CHROME BAR ── -->
    <rect width="{W}" height="36" fill="{chrome_bg}"/>
    <!-- traffic lights -->
    <circle cx="20" cy="18" r="6" fill="{dot1}"/>
    <circle cx="40" cy="18" r="6" fill="{dot2}"/>
    <circle cx="60" cy="18" r="6" fill="{dot3}"/>
    <!-- title -->
    <text x="{W // 2}" y="23" text-anchor="middle"
      font-family="{MONO}" font-size="12" fill="{chrome_txt}">cargo check -- kharataditya</text>
    <!-- timestamp right -->
    <text x="{W - 16}" y="23" text-anchor="end"
      font-family="{MONO}" font-size="11" fill="{t_muted}">{today}</text>

    <!-- ── COMPILING LINE ── -->
    <text x="16" y="62" font-family="{MONO}" font-size="12.5" fill="{t_note}" font-weight="700">   Compiling</text>
    <text x="106" y="62" font-family="{MONO}" font-size="12.5" fill="{t_white}">kharataditya v0.0.0</text>
    <text x="295" y="62" font-family="{MONO}" font-size="12.5" fill="{t_dim}">(github.com/kharataditya)</text>

    <!-- ═══════════════════════════════════════════════════════════
         DIAGNOSTIC BLOCK 1 — identity
         ═══════════════════════════════════════════════════════════ -->

    <!-- error[E0282]: cannot infer enough context -->
    <text x="16" y="90" font-family="{MONO}" font-size="12.5" fill="{t_error}" font-weight="700">error</text>
    <text x="51" y="90" font-family="{MONO}" font-size="12.5" fill="{t_dim}">[E0282]</text>
    <text x="105" y="90" font-family="{MONO}" font-size="12.5" fill="{t_white}">: cannot infer enough context</text>

    <!--  --> src/identity.rs:1:1 -->
    <text x="16" y="108" font-family="{MONO}" font-size="12" fill="{t_arrow}">  --&gt;</text>
    <text x="51" y="108" font-family="{MONO}" font-size="12" fill="{t_dim}">src/identity.rs:1:1</text>

    <!-- gutter + source line -->
    <text x="16" y="124" font-family="{MONO}" font-size="12" fill="{t_pipe}">   |</text>
    <text x="16" y="140" font-family="{MONO}" font-size="12" fill="{t_gutter}"> 1 |</text>
    <text x="56" y="140" font-family="{MONO}" font-size="12" fill="{t_code}">let developer = /* you tell me */;</text>
    <text x="16" y="156" font-family="{MONO}" font-size="12" fill="{t_pipe}">   |</text>
    <!-- underline row -->
    <text x="16" y="172" font-family="{MONO}" font-size="12" fill="{t_pipe}">   |</text>
    <text x="56" y="172" font-family="{MONO}" font-size="12" fill="{t_error}">    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ type annotation required</text>

    <!-- note + help -->
    <text x="16" y="190" font-family="{MONO}" font-size="12" fill="{t_pipe}">   |</text>
    <text x="16" y="206" font-family="{MONO}" font-size="12" fill="{t_pipe}">   =</text>
    <text x="36" y="206" font-family="{MONO}" font-size="12" fill="{t_note}" font-weight="700">note:</text>
    <text x="78" y="206" font-family="{MONO}" font-size="12" fill="{t_dim}">IIIT Bhopal &apos;29 · DeFi Protocol Eng · AI Safety · Full-Stack</text>

    <text x="16" y="222" font-family="{MONO}" font-size="12" fill="{t_pipe}">   =</text>
    <text x="36" y="222" font-family="{MONO}" font-size="12" fill="{t_help}" font-weight="700">help:</text>
    <text x="78" y="222" font-family="{MONO}" font-size="12" fill="{t_dim}">consider annotating: Aditya Kharat &lt;@kharataditya&gt;</text>

    <!-- ═══════════════════════════════════════════════════════════
         DIAGNOSTIC BLOCK 2 — stack
         ═══════════════════════════════════════════════════════════ -->

    <!-- warning[W0001]: unused potential detected -->
    <text x="16" y="248" font-family="{MONO}" font-size="12.5" fill="{t_warn}" font-weight="700">warning</text>
    <text x="72" y="248" font-family="{MONO}" font-size="12.5" fill="{t_dim}">[W0001]</text>
    <text x="130" y="248" font-family="{MONO}" font-size="12.5" fill="{t_white}">: unused potential detected</text>

    <text x="16" y="264" font-family="{MONO}" font-size="12" fill="{t_arrow}">  --&gt;</text>
    <text x="51" y="264" font-family="{MONO}" font-size="12" fill="{t_dim}">src/stack.rs:3:5</text>

    <text x="16" y="280" font-family="{MONO}" font-size="12" fill="{t_pipe}">   |</text>
    <text x="16" y="296" font-family="{MONO}" font-size="12" fill="{t_gutter}"> 3 |</text>
    <text x="56" y="296" font-family="{MONO}" font-size="12" fill="{t_code}">protocols: Rust, Anchor, Solidity, Foundry, Slither,</text>
    <text x="16" y="312" font-family="{MONO}" font-size="12" fill="{t_gutter}"> 4 |</text>
    <text x="56" y="312" font-family="{MONO}" font-size="12" fill="{t_code}">ai_data:   Python, PyTorch, DuckDB, Dagster, FinBERT,</text>
    <text x="16" y="328" font-family="{MONO}" font-size="12" fill="{t_gutter}"> 5 |</text>
    <text x="56" y="328" font-family="{MONO}" font-size="12" fill="{t_code}">product:   TypeScript, Next.js, Flutter, Supabase, C++,</text>
    <text x="16" y="344" font-family="{MONO}" font-size="12" fill="{t_pipe}">   |</text>
    <text x="56" y="344" font-family="{MONO}" font-size="12" fill="{t_warn}">   ^^^^^^^^^ `shipped` has side-effects: PredictEx · Nearby (1.5k+ users)</text>

    <text x="16" y="360" font-family="{MONO}" font-size="12" fill="{t_pipe}">   =</text>
    <text x="36" y="360" font-family="{MONO}" font-size="12" fill="{t_note}" font-weight="700">note:</text>
    <text x="78" y="360" font-family="{MONO}" font-size="12" fill="{t_dim}">{repos} public crates · {stars} stars · {followers} followers · last push {last_push}</text>

    <!-- ── LANG BAR ── -->
    {lbar}

    <!-- ── FINAL LINES ── -->
    <text x="16" y="416" font-family="{MONO}" font-size="12.5" fill="{t_note}" font-weight="700">note:</text>
    <text x="56" y="416" font-family="{MONO}" font-size="12" fill="{t_dim}">for further research see `Covert Code Sabotage Monitoring` and `Zipper PoCs`</text>

    <text x="16" y="438" font-family="{MONO}" font-size="12.5" fill="{t_error}" font-weight="700">error</text>
    <text x="51" y="438" font-family="{MONO}" font-size="12.5" fill="{t_white}">: could not compile</text>
    <text x="221" y="438" font-family="{MONO}" font-size="12.5" fill="{t_note}">`kharataditya`</text>
    <text x="336" y="438" font-family="{MONO}" font-size="12.5" fill="{t_dim}">  (probably debugging)</text>

  </g>

</svg>"""

    return svg

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    is_demo = "--demo" in sys.argv

    if is_demo:
        print("[demo] Using static demo data, no API calls.")
        data = DEMO_DATA
    else:
        username = resolve_username(sys.argv)
        print(f"[info] Fetching data for: {username}")
        try:
            data = fetch_github_data(username)
            print(
                f"[info] repos={data['public_repos']} stars={data['total_stars']} "
                f"followers={data['followers']} last_push={data['last_push']}"
            )
        except (HTTPError, URLError) as exc:
            print(f"[warn] API request failed ({exc}). Falling back to demo data.")
            data = DEMO_DATA

    os.makedirs(ASSETS_DIR, exist_ok=True)

    svg = build_svg(data, "light")
    out_path = os.path.join(ASSETS_DIR, "spec-card.svg")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(svg)
    print(f"[done] wrote {out_path}")


if __name__ == "__main__":
    main()
