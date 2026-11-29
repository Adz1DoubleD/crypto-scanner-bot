"""The website's page layout, its look and the Telegram text it shows as HTML."""

import html
import re

ICON = (
    "<link rel='icon' href=\"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' "
    "viewBox='0 0 100 100'><text y='.9em' font-size='90'>🤖</text></svg>\">"
)

NAV = (
    ("", "📊 Overview"),
    ("positions", "📁 Positions"),
    ("watch", "👀 Watch Picks"),
    ("tokens", "🎯 Tokens"),
    ("health", "🩺 Health"),
    ("balances", "₿ Balances"),
)

STYLE = """
:root {
  color-scheme: light;
  --bg: #f6f7f9; --card: #ffffff; --text: #1c2128; --muted: #5b6573;
  --line: #dde1e6; --accent: #1f6feb; --accent-text: #ffffff; --code: #eef1f4;
  --up: #257de0; --down: #ec4647; --grid: #e7e7e7; --axis: #c2c2c2;
  --good: #006c10; --bad: #c62828;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #0f1216; --card: #181c22; --text: #e6e9ed; --muted: #9aa4b1;
    --line: #2b313a; --accent: #4c8dff; --accent-text: #0b0d10; --code: #222831;
    --up: #338ced; --down: #eb6263; --grid: #303030; --axis: #474747;
    --good: #53c556; --bad: #eb6263;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #0f1216; --card: #181c22; --text: #e6e9ed; --muted: #9aa4b1;
  --line: #2b313a; --accent: #4c8dff; --accent-text: #0b0d10; --code: #222831;
  --up: #338ced; --down: #eb6263; --grid: #303030; --axis: #474747;
  --good: #53c556; --bad: #eb6263;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
header {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 12px 16px; background: var(--card); border-bottom: 1px solid var(--line);
}
header a { color: var(--text); text-decoration: none; font-weight: 600; }
header form { margin: 0; }
nav {
  display: flex; gap: 6px; overflow-x: auto; padding: 8px 16px;
  background: var(--card); border-bottom: 1px solid var(--line);
}
nav a {
  white-space: nowrap; padding: 6px 10px; border-radius: 8px; color: var(--muted);
  text-decoration: none; font-size: 0.92rem;
}
nav a.on { background: var(--code); color: var(--text); font-weight: 600; }
main { max-width: 960px; margin: 0 auto; padding: 16px; }
h1 { font-size: 1.35rem; margin: 8px 0 16px; }
h2 { font-size: 1.05rem; margin: 24px 0 8px; color: var(--muted); }
h3 { font-size: 0.95rem; margin: 0 0 8px; }
a { color: var(--accent); }
.card {
  background: var(--card); border: 1px solid var(--line); border-radius: 10px;
  padding: 14px 16px; margin: 0 0 12px; overflow-wrap: anywhere;
}
.wide { overflow-x: auto; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.grid .card { margin: 0; }
.tabs { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 12px; }
.tabs a {
  padding: 6px 12px; border-radius: 999px; border: 1px solid var(--line);
  color: var(--text); text-decoration: none; font-size: 0.9rem; background: var(--card);
}
.tabs a.on { background: var(--accent); color: var(--accent-text); border-color: var(--accent); }
button {
  padding: 10px 14px; font: inherit; border: 0; border-radius: 8px;
  background: var(--accent); color: var(--accent-text); cursor: pointer;
}
button.quiet { background: transparent; color: var(--muted); padding: 4px 8px; }
a.button {
  display: inline-block; margin: 8px 8px 0 0; padding: 9px 14px; border-radius: 8px;
  background: var(--accent); color: var(--accent-text); text-decoration: none;
}
a.button.quiet { background: transparent; color: var(--accent); border: 1px solid var(--line); }
.muted { color: var(--muted); }
.text { white-space: pre-wrap; }
.up { color: var(--good); }
.down { color: var(--bad); }
code { background: var(--code); border-radius: 6px; font-size: 0.92em; padding: 1px 5px; }
.note { border-color: var(--accent); }
.alert { border-color: var(--bad); }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { color: var(--muted); font-weight: 600; white-space: nowrap; }
td.num, th.num { text-align: right; white-space: nowrap; }
tr:last-child td { border-bottom: 0; }
svg.chart { display: block; width: 100%; height: auto; }
svg.chart text { fill: var(--muted); font-size: 11px; font-variant-numeric: tabular-nums; }
svg.chart .grid { stroke: var(--grid); stroke-width: 1; }
svg.chart .axis { stroke: var(--axis); stroke-width: 1; }
svg.chart .hit { fill: transparent; }
svg.chart g:hover .mark { opacity: 0.75; }
svg.chart .point .dot { opacity: 0; }
svg.chart .point:hover .dot { opacity: 1; }
.legend { display: flex; gap: 16px; font-size: 0.85rem; color: var(--muted); margin: 6px 0 0; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; }
"""


def markdown(text: str | None) -> str:
    """Turn the bot's Telegram Markdown (bold and code) into safe HTML."""
    out = html.escape(text or "")
    out = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", out)
    return re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", out)


def page(title: str, body: str, home: str, path: str = "", token: str = "") -> str:
    """A whole page: the header, the menu when signed in, then the body."""
    logout = (
        f"<form method='post' action='{home}logout'>"
        f"<input type='hidden' name='csrf' value='{token}'>"
        "<button class='quiet' type='submit'>Log out</button></form>"
        if token
        else ""
    )
    section = path.strip("/").split("/")[0]
    nav = (
        "<nav>"
        + "".join(
            f"<a href='{home}{link}'{' class=on' if link == section else ''}>{label}</a>"
            for link, label in NAV
        )
        + "</nav>"
        if token
        else ""
    )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(title)}</title>{ICON}<style>{STYLE}</style></head><body>"
        f"<header><a href='{home}'>🤖 Crypto Scanner</a>{logout}</header>{nav}"
        f"<main>{body}</main></body></html>"
    )
