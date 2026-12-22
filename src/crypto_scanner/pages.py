"""The website's page layout, its look, its icons, the popup that asks first,
and the scanner's messages shown as headings and lists, or as plain text."""

import html
import re

from .helpers import EMOJI, TREE
from .jobs import REPORTED
from .loading import LOADING
from .settings import ACCESS

PATHS = {
    "logo": "M12 8V4H8 M4 8h16v12H4z M2 14h2 M20 14h2 M9 13v2 M15 13v2",
    "overview": "M3 3v18h18 M7 16v-5 M12 16V8 M17 16v-9",
    "positions": "M4 7h16v13H4z M9 7V4h6v3",
    "watch": "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z "
    "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    "tokens": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z "
    "M12 6a6 6 0 1 0 0 12 6 6 0 0 0 0-12z M12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    "alerts": "M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9 M10.3 21a1.94 1.94 0 0 0 3.4 0",
    "health": "M22 12h-4l-3 9L9 3l-3 9H2",
    "balances": "M20 7H5a2 2 0 0 1 0-4h13v4 M3 5v14a2 2 0 0 0 2 2h15V7 M16 14h.01",
    "settings": "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M19.4 15a1.65 1.65 0 0 0 "
    ".33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 "
    "1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 "
    "1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 "
    ".33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 "
    "9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 "
    "0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 "
    "0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 "
    "1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 "
    "1.65 0 0 0-1.51 1z",
    "new": "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z",
    "trending": "M22 7l-8.5 8.5-5-5L2 17 M16 7h6v6",
    "down": "M22 17l-8.5-8.5-5 5L2 7 M16 17h6v-6",
    "check": "M20 6L9 17l-5-5",
    "x": "M18 6L6 18 M6 6l12 12",
    "alert": "M12 3l10 18H2z M12 9v5 M12 17h.01",
    "cart": "M3 3h2l2.4 12.2a2 2 0 0 0 2 1.6h8.7a2 2 0 0 0 2-1.6L22 7H6 "
    "M9 21h.01 M18 21h.01",
    "coins": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z "
    "M15 8.5c-.5-1-1.6-1.5-3-1.5-2 0-3 1-3 2.2 0 3 6 1.6 6 4.6 0 1.2-1 2.2-3 2.2"
    "-1.4 0-2.5-.5-3-1.5 M12 5v2 M12 17v2",
    "clock": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z M12 6v6l4 2",
    "database": "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3z "
    "M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6 M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
    "clean": "M3 6h18 M8 6V4h8v2 M19 6l-1 14H6L5 6",
    "install": "M12 3v12 M7 10l5 5 5-5 M5 21h14",
    "refresh": "M21 12a9 9 0 1 1-9-9c2.5 0 4.9 1 6.7 2.7L21 8 M21 3v5h-5",
    "package": "M21 8l-9-5-9 5 9 5 9-5z M3 8v8l9 5 9-5V8 M12 13v8",
    "web": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20z M2 12h20 "
    "M12 2a15 15 0 0 1 0 20 15 15 0 0 1 0-20",
    "pause": "M8 5v14 M16 5v14",
    "link": "M15 3h6v6 M10 14L21 3 M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 "
    "1 2-2h6",
    "chart": "M3 3v18h18 M7 14l4-4 4 4 5-6",
    "data": "M4 4h16v6H4z M4 14h16v6H4z M8 7h.01 M8 17h.01",
    "prev": "M15 18l-6-6 6-6",
    "next": "M9 18l6-6-6-6",
}
EMOJI_ICONS = {
    "🔴": ("dot", "bad"),
    "🟢": ("dot", "good"),
    "🟡": ("dot", "warn"),
    "✅": ("check", "good"),
    "💚": ("check", "good"),
    "❌": ("x", "bad"),
    "⚠️": ("alert", "warn"),
    "⚠": ("alert", "warn"),
    "🚨": ("alert", "bad"),
    "🔥": ("alert", "bad"),
    "💰": ("coins", "good"),
    "🛒": ("cart", ""),
    "👀": ("watch", ""),
    "🆕": ("new", ""),
    "🦄": ("new", ""),
    "📈": ("trending", ""),
    "📉": ("down", "bad"),
    "🧹": ("clean", ""),
    "⏰": ("clock", "warn"),
    "⏳": ("clock", ""),
    "🗄️": ("database", ""),
    "🗄": ("database", ""),
    "💼": ("positions", ""),
    "📦": ("package", "warn"),
    "🌐": ("web", ""),
    "⏸️": ("pause", ""),
    "⏸": ("pause", ""),
    "📊": ("overview", ""),
}
NAV = (
    ("", "overview", "Overview"),
    ("positions", "positions", "Positions"),
    ("tokens", "tokens", "Tokens"),
)
FAVICON = (
    "<link rel='icon' href=\"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' "
    "viewBox='0 0 24 24' fill='none' stroke='%231f6feb' stroke-width='2' "
    "stroke-linecap='round' stroke-linejoin='round'><path d='"
    + PATHS["logo"]
    + "'/></svg>\">"
)


def icon(name: str, tone: str = "") -> str:
    """A line icon; tone colours it good, warn or bad."""
    cls = f"icon {tone}".strip()
    if name == "dot":
        return (
            f"<svg class='{cls} dot' viewBox='0 0 24 24' aria-hidden='true'>"
            "<circle cx='12' cy='12' r='6'/></svg>"
        )
    return (
        f"<svg class='{cls}' viewBox='0 0 24 24' aria-hidden='true'>"
        f"<path d='{PATHS[name]}'/></svg>"
    )


def heading(name: str, text: str, level: int = 1) -> str:
    """A heading with its icon in front."""
    return f"<h{level}>{icon(name)}{html.escape(text)}</h{level}>"


STYLE = """
:root {
  color-scheme: light;
  --bg: #f4f5f7; --card: #ffffff; --text: #16191d; --muted: #5d6672;
  --line: #dde1e6; --accent: #1f6feb; --accent-text: #ffffff; --code: #eef1f4;
  --up: #1f6feb; --down: #c62828; --grid: #e7e7e7; --axis: #c2c2c2;
  --good: #2e7d32; --bad: #c62828; --warn: #b26a00;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    color-scheme: dark;
    --bg: #0f1216; --card: #191d23; --text: #e8ebef; --muted: #98a2ae;
    --line: #2a3038; --accent: #4c8dff; --accent-text: #0b0d10; --code: #222831;
    --up: #4c8dff; --down: #ff6b6b; --grid: #303030; --axis: #474747;
    --good: #5cb860; --bad: #ff6b6b; --warn: #e3a33b;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #0f1216; --card: #191d23; --text: #e8ebef; --muted: #98a2ae;
  --line: #2a3038; --accent: #4c8dff; --accent-text: #0b0d10; --code: #222831;
  --up: #4c8dff; --down: #ff6b6b; --grid: #303030; --axis: #474747;
  --good: #5cb860; --bad: #ff6b6b; --warn: #e3a33b;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
.top {
  max-width: 640px; margin: 0 auto; padding: 12px 16px 8px;
  position: sticky; top: 0; z-index: 15; background: var(--bg);
  box-shadow: 0 -100vmax 0 100vmax var(--bg), 0 calc(1px - 100vmax) 0 100vmax var(--line);
  clip-path: inset(0 -100vmax -1px);
}
.top:has(~ main > h1 + .tabs) { box-shadow: 0 0 0 100vmax var(--bg); clip-path: inset(0 -100vmax); }
main > h1 + .tabs {
  position: sticky; top: var(--top, 0); z-index: 14; background: var(--bg);
  margin: 0 0 12px; padding: 4px 0 10px;
  box-shadow: 0 -100vmax 0 100vmax var(--bg), 0 calc(1px - 100vmax) 0 100vmax var(--line);
  clip-path: inset(0 -100vmax -1px);
}
header {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  margin: 0 0 12px; min-height: 40px;
}
header a { color: var(--text); text-decoration: none; font-weight: 700; font-size: 18px; }
header .brand { display: flex; align-items: center; gap: 16px; min-width: 0; }
header .icons { display: flex; align-items: center; gap: 20px; }
[id] { scroll-margin-top: calc(var(--top, 0px) + 16px); }
header a.bar {
  display: flex; padding: 8px; margin: -8px; border-radius: 10px; color: var(--text);
  transition: background-color .15s;
}
@media (hover: hover) { header a.bar:hover { background: var(--line); } }
header a.bar svg.icon { width: 24px; height: 24px; margin: 0; }
header form { margin: 0; }
[hidden] { display: none !important; }
header button.pill { display: inline-flex; align-items: center; gap: 4px; border-radius: 18px; }
header button.pill svg.icon { margin: 0; }
.tip {
  position: fixed; right: 12px; left: 12px; max-width: 360px; margin-left: auto; z-index: 20;
  padding: 14px 52px 14px 16px; border-radius: 14px; background: var(--card);
  color: var(--text); border: 1px solid var(--line);
}
.tip .close { position: absolute; top: 6px; right: 6px; }
nav {
  display: flex; flex-wrap: wrap; gap: 6px; padding: 0 0 4px;
}
nav a {
  white-space: nowrap; padding: 6px 12px; border-radius: 999px; color: var(--text);
  text-decoration: none; font-size: 0.92rem; border: 1px solid var(--line);
  background: var(--card);
}
nav a.on { background: var(--accent); color: var(--accent-text); border-color: var(--accent); }
main { max-width: 640px; margin: 0 auto; padding: 16px 16px 48px; }
h1 { font-size: 22px; margin: 0 0 12px; display: flex; align-items: center; }
h2 {
  font-size: 15px; text-transform: uppercase; letter-spacing: .04em;
  color: var(--muted); margin: 20px 0 8px; display: flex; align-items: center;
}
h3 { font-size: 0.95rem; margin: 0 0 8px; }
.heading { display: flex; align-items: center; justify-content: space-between; margin: 20px 0 8px; }
.heading h2 { margin: 0; }
.alerted { position: relative; }
.alerted .close { position: absolute; top: 8px; right: 8px; }
.alerted > p:first-of-type { padding-right: 40px; }
a { color: var(--accent); }
.card {
  background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: 14px 16px; margin: 0 0 12px; overflow-wrap: anywhere;
}
.picks { display: flex; gap: 8px; }
.picks button { flex: 1; background: transparent; color: var(--text); border: 1px solid var(--line); }
.picks button[aria-pressed=true] { background: var(--accent); color: var(--accent-text); border-color: var(--accent); }
.wide { overflow-x: auto; }
.wide th, .wide td { overflow-wrap: normal; white-space: nowrap; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.grid .card { margin: 0; }
.tabs { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 12px; }
.tag { font-size: 12px; border: 1px solid var(--line); border-radius: 6px;
  padding: 1px 6px; margin-left: 6px; color: var(--muted); white-space: nowrap;
  display: inline-block; font-weight: 400; }
tr.group th {
  text-align: left; font-size: 12px; text-transform: uppercase; letter-spacing: .04em;
  color: var(--muted); padding-top: 14px;
}
.tabs a {
  padding: 6px 12px; border-radius: 999px; border: 1px solid var(--line);
  color: var(--text); text-decoration: none; font-size: 0.9rem; background: var(--card);
}
.tabs a.on { background: var(--accent); color: var(--accent-text); border-color: var(--accent); }
button {
  padding: 10px 16px; font: inherit; font-weight: 600; border: 0; border-radius: 10px;
  background: var(--accent); color: var(--accent-text); cursor: pointer; white-space: nowrap;
}
button.quiet, button.ghost { background: transparent; color: var(--text); border: 1px solid var(--line); }
a.button {
  display: inline-block; margin: 8px 8px 0 0; padding: 10px 16px; border-radius: 10px;
  font-weight: 600; background: var(--accent); color: var(--accent-text);
  text-decoration: none; white-space: nowrap;
}
a.button.quiet { background: transparent; color: var(--text); border: 1px solid var(--line); }
.muted { color: var(--muted); }
.text { white-space: pre-wrap; }
.grid.two { grid-template-columns: repeat(2, 1fr); }
.grid.two .card { padding: 12px; }
.grid.two p { margin: 2px 0 0; font-size: 0.85rem; }
.result { font-size: 22px; font-weight: 700; }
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
svg.chart text { fill: var(--muted); font-size: 14px; font-variant-numeric: tabular-nums; }
svg.chart .grid { stroke: var(--grid); stroke-width: 1; }
svg.chart .axis { stroke: var(--axis); stroke-width: 1; }
svg.chart .hit { fill: transparent; }
svg.chart g:hover .mark { opacity: 0.75; }
svg.chart .point .dot { opacity: 0; }
svg.chart .point:hover .dot { opacity: 1; }
.legend { display: flex; gap: 16px; font-size: 0.85rem; color: var(--muted); margin: 6px 0 0; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; }
form { margin: 0; }
label { display: block; margin: 0 0 12px; color: var(--muted); font-size: 0.92rem; }
label input, label select {
  display: block; width: 100%; margin-top: 4px; padding: 9px 10px; font: inherit;
  color: var(--text); background: var(--bg); border: 1px solid var(--line); border-radius: 8px;
}
.row { display: flex; align-items: center; gap: 10px; padding: 10px 0; border-bottom: 1px solid var(--line); }
.row:last-child { border-bottom: 0; }
.row .grow { flex: 1; min-width: 0; }
.row.stack { flex-direction: column; align-items: stretch; }
.row .sub { display: block; color: var(--muted); font-size: 0.85rem; }
.row form, .row .button { flex: none; }
label.row { margin: 0; color: var(--text); font-size: inherit; }
label.row input { display: inline-block; margin: 0; flex: none; }
label.row.bad input { border-color: var(--bad); }
form.card > button[type=submit] { margin-top: 12px; }
form.card > label.row:last-of-type { border-bottom: 0; }
.row input { width: 110px; padding: 7px 8px; font: inherit; color: var(--text); background: var(--bg); border: 1px solid var(--line); border-radius: 8px; text-align: right; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.actions form, .actions .button { margin: 0; }
.card > .actions { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--line); }
button.small, a.button.small { padding: 4px 10px; font-size: 13px; }
button.danger { background: var(--bad); color: #fff; }
button.ghost { background: transparent; color: var(--accent); border: 1px solid var(--line); }
.modes { display: flex; gap: 6px; flex-wrap: wrap; }
.modes button { background: var(--card); color: var(--text); border: 1px solid var(--line); }
.modes button.on { background: var(--accent); color: var(--accent-text); border-color: var(--accent); }
dialog.confirm {
  width: calc(100% - 32px); max-width: 400px; padding: 20px; border: 1px solid var(--line);
  border-radius: 12px; background: var(--card); color: var(--text);
}
dialog.confirm::backdrop { background: rgb(0 0 0 / 0.5); }
dialog.confirm h2 {
  display: block; margin: 0 0 8px; font-size: 1.1rem; color: var(--text);
  text-transform: none; letter-spacing: 0;
}
dialog.confirm label { margin: 0 0 16px; }
dialog.confirm p { margin: 0 0 16px; color: var(--muted); }
svg.icon {
  width: 1.1em; height: 1.1em; flex: none; vertical-align: -0.18em; margin-right: 6px;
  fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round;
}
svg.icon.after { margin: 0 0 0 6px; }
svg.icon.dot { fill: currentColor; stroke: none; width: 0.8em; height: 0.8em; vertical-align: -0.05em; }
svg.icon.good { color: var(--good); }
svg.icon.warn { color: var(--warn); }
svg.icon.bad { color: var(--bad); }
h1 svg.icon { color: var(--accent); }
header a, nav a { display: inline-flex; align-items: center; }
.message h3 { display: flex; align-items: center; margin: 12px 0 6px; font-size: 1rem; }
.message h3:first-child { margin-top: 0; }
.message ul { margin: 0 0 8px; padding-left: 20px; }
.message li { margin: 2px 0; }
.message p { margin: 6px 0; }
button, a.button, nav a, .tabs a { transition: filter .15s, background-color .15s, border-color .15s; }
@media (hover: hover) {
  button:hover, a.button:hover { filter: brightness(1.12); }
  button.quiet:hover, button.ghost:hover, a.button.quiet:hover { background: var(--code); filter: none; }
  nav a:hover { background: var(--code); color: var(--text); }
  .tabs a:hover { border-color: var(--accent); }
  tr:hover td { background: var(--code); }
  a:hover { text-decoration-thickness: 2px; }
}
"""

DEVICE_SCRIPT = (
    "<script>"
    "(function(){var s=document.currentScript.dataset,home=s.home;"
    "function post(p,f){var d=new FormData();d.append('csrf',s.token);for(var k in f)d.append(k,f[k]);"
    "return fetch(home+p,{method:'POST',body:d,credentials:'same-origin'}).then(function(x){if(!x.ok)throw 0;return x})}"
    "function bytes(k){var p='='.repeat((4-k.length%4)%4),r=atob((k+p).replace(/-/g,'+').replace(/_/g,'/')),a=new Uint8Array(r.length);"
    "for(var i=0;i<r.length;i++)a[i]=r.charCodeAt(i);return a}"
    "var canFinger=!!(window.PublicKeyCredential&&PublicKeyCredential.parseCreationOptionsFromJSON);"
    "var canPush=!!(s.key&&'serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window);"
    "function fingerOn(){return post('passkey/register/options',{}).then(function(x){return x.json()}).then(function(o){"
    "return navigator.credentials.create({publicKey:PublicKeyCredential.parseCreationOptionsFromJSON(o)})}).then(function(c){"
    "return post('passkey/register',{credential:JSON.stringify(c.toJSON())})})}"
    "function worker(){return navigator.serviceWorker.register(home+'sw.js').then(function(){return navigator.serviceWorker.ready})}"
    "function pushOn(){return Notification.requestPermission().then(function(p){if(p!=='granted')throw 0;return worker()}).then(function(r){"
    "return r.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes(s.key)})}).then(function(sub){"
    "return post('push',{phone:JSON.stringify(sub.toJSON())})})}"
    "function pushOff(){return worker().then(function(r){return r.pushManager.getSubscription()}).then(function(sub){"
    "return sub?sub.unsubscribe():null}).then(function(){return post('push',{off:'1'})})}"
    "function wire(id,can,on,turnOn,turnOff){var r=document.getElementById(id);if(!r||!can)return;r.hidden=false;"
    "var b=r.querySelector('button'),n=r.querySelector('.muted');b.onclick=function(){(on?turnOff():turnOn()).then(function(){"
    'location.reload()}).catch(function(){n.textContent="Didn\'t work. Try again."})}}'
    "wire('finger-row',canFinger,s.finger,fingerOn,function(){return post('passkey/remove',{})});"
    "wire('push-row',canPush,s.push,pushOn,pushOff);"
    "if(document.getElementById('finger-row')||!window.HTMLDialogElement||!matchMedia('(pointer: coarse)').matches)return;"
    "try{if(localStorage.getItem('scanner-setup-asked'))return}catch(e){return}"
    "var wantFinger=canFinger&&!s.finger&&PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable?"
    "PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable():Promise.resolve(false);"
    "var wantPush=Promise.resolve(canPush&&!s.push&&Notification.permission==='default');"
    "Promise.all([wantPush,wantFinger]).then(function(w){if(!w[0]&&!w[1])return;"
    'function row(name,key){return \'<div class="row"><span class="grow">\'+name+\'</span><span class="muted">Off</span>\'+'
    '\'<button type="button" class="small" data-setup="\'+key+\'">Turn On</button></div>\'}'
    "var d=document.createElement('dialog');d.className='confirm';"
    "d.innerHTML='<h2>Set Up This Device</h2><p>You can change these later in Settings.</p>'+"
    "(w[0]?row('Notifications','push'):'')+(w[1]?row('Fingerprint Login','finger'):'')+"
    '\'<div class="actions" style="margin-top:16px"><button type="button" class="ghost">Not Now</button></div>\';'
    "var c=d.querySelector('.ghost');"
    "d.querySelectorAll('[data-setup]').forEach(function(b){b.onclick=function(){var n=b.parentNode.querySelector('.muted');"
    "(b.dataset.setup==='push'?pushOn():fingerOn()).then(function(){n.textContent='On';b.hidden=true;c.textContent='Done'})"
    '.catch(function(){n.textContent="Didn\'t work. Try in Settings."})}});'
    "c.onclick=function(){d.close()};d.addEventListener('close',function(){"
    "try{localStorage.setItem('scanner-setup-asked','1')}catch(e){}d.remove()});"
    "document.body.appendChild(d);d.showModal()}).catch(function(){})})()"
    "</script>"
)
THEME = (
    "<script>try{var t=localStorage.getItem('theme');if(t==='light'||t==='dark')"
    "document.documentElement.dataset.theme=t}catch(e){}"
    "function setTheme(v){var d=document.documentElement;"
    "if(v==='auto')delete d.dataset.theme;else d.dataset.theme=v;"
    "try{v==='auto'?localStorage.removeItem('theme'):localStorage.setItem('theme',v)"
    "}catch(e){}document.querySelectorAll('[data-pick]').forEach(function(b){"
    "b.setAttribute('aria-pressed',b.dataset.pick===v)})}</script>"
)
CONFIRM_SCRIPT = (
    "<script>document.addEventListener('submit',function(e){var f=e.target;"
    "if(!f.hasAttribute('data-confirm')||f.dataset.sure||!window.HTMLDialogElement)"
    "return;e.preventDefault();var d=document.createElement('dialog');"
    "d.className='confirm';d.innerHTML='<h2></h2><p></p><div class=\"actions\">"
    '<button type="button" class="danger"></button><button type="button" '
    'class="ghost">Cancel</button></div>\';'
    "d.querySelector('h2').textContent=f.dataset.confirm;"
    "var p=d.querySelector('p');p.textContent=f.dataset.detail||'';"
    "p.hidden=!f.dataset.detail;var b=d.querySelectorAll('button');"
    "b[0].textContent=f.dataset.yes||'Yes';"
    "if(f.hasAttribute('data-safe'))b[0].className='';"
    "b[0].onclick=function(){f.dataset.sure=1;d.close();f.requestSubmit()};"
    "b[1].onclick=function(){d.close()};"
    "d.addEventListener('close',function(){d.remove()});"
    "document.body.appendChild(d);d.showModal()},true);"
    "document.addEventListener('click',function(e){var a=e.target.closest("
    "'a[data-ask]'),t=document.querySelector('[name=csrf]');"
    "if(!a||!t||!window.HTMLDialogElement)return;e.preventDefault();"
    "var d=document.createElement('dialog');d.className='confirm';"
    'd.innerHTML=\'<h2></h2><form method="post"><input type="hidden" '
    'name="csrf"><label><span></span><input name="name" required></label>'
    '<div class="actions"><button type="submit"></button><button '
    'type="button" class="ghost">Cancel</button></div></form>\';'
    "var f=d.querySelector('form'),i=d.querySelector('[name=name]');"
    "d.querySelector('h2').textContent=a.dataset.ask;"
    "d.querySelector('label span').textContent=a.dataset.field;"
    "f.action=a.href;f.elements.csrf.value=t.value;"
    "i.maxLength=+a.dataset.max||100;i.value=a.dataset.value||'';"
    "d.querySelector('[type=submit]').textContent=a.dataset.yes;"
    "d.querySelector('.ghost').onclick=function(){d.close()};"
    "d.addEventListener('close',function(){d.remove()});"
    "document.body.appendChild(d);d.showModal();i.select()})</script>"
)


def _inline(text: str) -> str:
    out = html.escape(text)
    out = re.sub(r"\\([_*\[`])", lambda m: f"&#{ord(m[1])};", out)
    out = re.sub(r"`([^`\n]+)`", r"\1", out)
    out = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", out)
    out = EMOJI.sub(
        lambda m: icon(*EMOJI_ICONS[m[0]]) if m[0] in EMOJI_ICONS else "", out
    )
    return re.sub(r"\s{2,}", " ", out).strip()


def message(text: str | None) -> str:
    """A scanner message as HTML: a line that's only a bold title becomes a
    heading, tree and bullet lines a list, anything else a paragraph, and
    emojis icons."""
    out = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        items: list[str] = []
        for line in block.split("\n"):
            if not line.strip():
                continue
            if TREE.match(line):
                items.append(f"<li>{_inline(TREE.sub('', line))}</li>")
                continue
            if items:
                out.append(f"<ul>{''.join(items)}</ul>")
                items = []
            bare = EMOJI.sub("", line).strip()
            if re.fullmatch(r"\*[^*]+\*(\s*\([^)]*\))?", bare):
                first = EMOJI.search(line)
                if first:
                    line = line[: first.end()] + EMOJI.sub("", line[first.end() :])
                out.append(f"<h3>{_inline(line)}</h3>")
            else:
                out.append(f"<p>{_inline(line)}</p>")
        if items:
            out.append(f"<ul>{''.join(items)}</ul>")
    return f"<div class='message'>{''.join(out)}</div>"


def page(
    title: str,
    body: str,
    home: str,
    path: str = "",
    token: str = "",
    own_login: bool = True,
    device_state: dict[str, str] | None = None,
    host: tuple[str, str] | None = None,
) -> str:
    """A whole page: the header, the menu when signed in, then the body. Log Out
    shows only when the scanner has its own login; inside a host, host is its
    (address, name) for a link back."""
    logout = (
        f"<form method='post' action='{home}logout'>"
        f"<input type='hidden' name='csrf' value='{token}'>"
        "<button class='quiet' type='submit'>Log Out</button></form>"
        if token and own_login
        else ""
    )
    section = path.strip("/").split("/")[0]
    nav = (
        "<nav>"
        + "".join(
            f"<a href='{home}{link}'{' class=on' if link == section else ''}>"
            f"{icon(name)}{label}</a>"
            for link, name, label in NAV
        )
        + "</nav>"
        if token
        else ""
    )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{html.escape(title)}</title>{FAVICON}{THEME}<style>{STYLE}</style>"
        + (
            f"<link rel='manifest' href='{home}manifest.webmanifest'>"
            if own_login
            else ""
        )
        + ""
        "</head><body><div class='top'><header><span class='brand'>"
        + (
            f"<a class='bar' href='{html.escape(host[0])}' "
            f"aria-label='Back to {html.escape(host[1])}' "
            f"title='Back to {html.escape(host[1])}'>{icon('prev')}</a>"
            if host and token
            else ""
        )
        + f"<a href='{home}'>{icon('logo')}Crypto Scanner</a></span><span class='icons'>"
        + (
            "<button id='install' class='quiet small pill' type='button' hidden>"
            f"{icon('install')}Install</button>"
            if own_login
            else ""
        )
        + (
            f"<a class='bar' href='{home}health' "
            f"aria-label='{'Health problems' if REPORTED or ACCESS['alerts'] else 'Health'}' "
            f"title='{'Health problems' if REPORTED or ACCESS['alerts'] else 'Health'}'>"
            f"{icon('alert', 'warn' if REPORTED or ACCESS['alerts'] else '')}</a>"
            f"<a class='bar' href='{home}settings' aria-label='Settings' "
            f"title='Settings'>{icon('settings')}</a>"
            if token
            else ""
        )
        + ("" if host and token else logout)
        + f"</span></header>{nav}</div>"
        + "<script>(function(){var t=document.querySelector('.top');function s(){"
        "document.documentElement.style.setProperty('--top',t.offsetHeight+'px')}"
        "s();addEventListener('resize',s)})()</script>"
        + (
            "<div id='install-tip' class='tip' hidden>Tap Share (the square with an "
            "arrow), then <b>Add to Home Screen</b>.<button type='button' "
            "class='quiet small close' aria-label='Close'>✕</button></div>"
            "<script>if('serviceWorker' in navigator)navigator.serviceWorker"
            f".register('{home}sw.js').catch(function(){{}});"
            "(function(){var b=document.getElementById('install'),"
            "tip=document.getElementById('install-tip'),wait;"
            "if(matchMedia('(display-mode: standalone)').matches||navigator.standalone)"
            "return;var ios=/iPhone|iPad|iPod/.test(navigator.userAgent);"
            "function keep(on){try{on?localStorage.setItem('can-install','1'):"
            "localStorage.removeItem('can-install')}catch(x){}}"
            "try{b.hidden=!ios&&!localStorage.getItem('can-install')}catch(x){b.hidden=!ios}"
            "addEventListener('beforeinstallprompt',function(e){e.preventDefault();"
            "wait=e;b.hidden=false;keep(1)});setTimeout(function(){if(!wait&&!ios){"
            "b.hidden=true;keep(0)}},5000);b.onclick=function(){if(!wait){if(ios){"
            "tip.style.top="
            "b.closest('header').getBoundingClientRect().bottom+8+'px';tip.hidden="
            "!tip.hidden}return}wait.prompt();wait.userChoice.then(function(c){"
            "if(c.outcome==='accepted')b.hidden=true})};tip.onclick=function(){"
            "tip.hidden=true};addEventListener('appinstalled',function(){"
            "b.hidden=true;keep(0)})})()</script>"
            if own_login
            else ""
        )
        + f"<main>{body}</main>{CONFIRM_SCRIPT}"
        + LOADING.replace("REFRESH_ICON", icon("refresh"))
        + (
            DEVICE_SCRIPT.replace(
                "<script>",
                "<script "
                + " ".join(
                    f"data-{k}='{html.escape(v)}'" for k, v in device_state.items()
                )
                + ">",
                1,
            )
            if device_state and token and own_login
            else ""
        )
        + "</body></html>"
    )
