# crypto-scanner-bot

A self-hosted crypto scanner (🤖 Crypto Scanner) with its own website. It watches decentralised exchanges on Base for new tokens, audits them, and can buy and sell them from **your own wallet**. It runs on its own, or inside another `aiohttp` website.

> **Use at your own risk.** This is not financial advice. Trading new tokens is extremely risky: most fail, many are scams, and you can lose everything you put in. The software comes with no warranty (see [LICENSE](LICENSE)). Only use a separate wallet holding money you can afford to lose. You're responsible for your own trades, and for any tax or legal rules where you live.
>
> Not affiliated with Uniswap, Aerodrome, GoPlus, honeypot.is, GeckoTerminal, DEX Screener or any RPC provider.

**Status:** early work in progress. Formerly published as `pair-scanner-bot`. Up to 2.x it was a Telegram bot; from 3.0 everything is on its website.

## What it does

- **Finds new tokens.** It watches the Uniswap V2, Uniswap V3 and Aerodrome factories on Base for new pools paired with WETH.
- **Audits them.** It checks liquidity, the liquidity-to-market-cap ratio, locked LP, whether one wallet holds too much of the supply, taxes, contract security (GoPlus), honeypot risk (honeypot.is), and whether a sale actually goes through (simulated against the chain). Owner controls such as minting or an upgradeable contract reject a new pair, but not an established pool found by the Trending Token Monitor, since most large tokens have them.
- **Skips spam names.** A new token is rejected straight away if its ticker hides invisible characters (used to copy a real ticker), or if another token with the same ticker was found in the 24 hours before it. Scam launchers often relaunch the same names every hour or two.
- **Uniswap v4 Monitor (Beta): follows v4 pools without buying.** It has its own card on the Overview, simply **On** or **Off** (Off on a new install), apart from the other two monitors. While it's on, new v4 pools paired with ETH or WETH are checked, and the ones that pass become **v4 Beta** test picks, kept apart from Watch picks in Positions and in Stats. Buying on v4 isn't built yet. With only it on, real positions aren't touched: they sell only while the New or Trending Token Monitor is on. Only pools with no hook or a known launchpad hook (Clanker, Doppler) are looked at; any other hook is rejected, since a hook can block sales. Liquidity is checked by asking Uniswap's v4 Quoter what selling for `min_liquidity_eth` would take, and the token goes through GoPlus, the tax limit and the big-holder limit. Launchpad tokens are allowed owner controls, which their launchpad builds in. honeypot.is doesn't cover v4 yet, so instead the Quoter is asked to buy `buy_amount_eth` worth and sell it straight back: if the sale fails the token is a honeypot, and if more than a fifth is lost on the way it's rejected for high tax. That only tests the pool, so the token itself is tested too: a transfer of the token from Uniswap's pool to your wallet is simulated (nothing is sent), and a token that refuses it, as ones that only let chosen wallets trade do, is rejected as a honeypot. Each pick is then followed as if bought, priced from Uniswap's StateView, so the sell rules run on it and its result shows in the Watch & Beta stats.
- **Buys what passes,** when the monitor is on 💰 Live, up to your limits.
- **Judges every position by what a sale would really return.** Each minute it asks the exchange what selling would bring back and compares that with what the buy actually cost, so a thin pool's price can't fake a gain. If no quote comes back it falls back to the pool price.
- **Sells half** once a position is up by `half_sell_percent` (30% by default; 0 turns it off). The rest then sells at break-even instead of the stop-loss, so a rug after that costs far less.
- **Sells** on take-profit, stop-loss, trailing stop (it starts once a position is up by `trailing_start_percent`, 20% by default, so gains are protected before take-profit), rug (liquidity drop), dead token, a honeypot appearing later, or once it has been held for `max_hold_hours` (24 by default; 0 turns it off), so a stuck position can't sit open for days.
- **📈 Trending Token Monitor (optional):** buys established pools with strong one-hour momentum. It skips pools younger than `trending_min_pool_age_hours` (24 by default) and checks the pool's real liquidity on-chain before buying.
- **Alerts only when something needs you:** a buy that failed, a health problem (when it starts, if it's still there after 12 hours, and when it's fixed), and a monitor switched to Watch because the wallet ran low. Buys and sells aren't alerts: they're on Positions. Alerts go under **Recent Alerts** on the Health page (the last 200 are kept; ✕ clears one and **Clear All** the lot) and to your phone.
- **The website:** an overview with the wallet's balances (on Base and Ethereum), the monitors' modes and what runs next at the top, then the stats (each monitor and v4 Beta, with real money under Live and the rest under Watch & Beta) and charts of your running P&L, each sale's return and each Watch and v4 Beta pick's return; positions in three groups, **Live**, **Watch** and **v4 Beta**; tokens, with why they were rejected; health with the recent alerts, and every setting. Positions can be sold (one, or all at once) or removed, and tokens previewed, bought or removed. **⚙️ Settings → Data** downloads every token or position as a CSV file and clears the archive or every token. Anything that spends, sells or deletes asks first.

## Safety

- **A mode for each monitor, set under Monitors on the Overview.** The 🆕 New Token Monitor and the 📈 Trending Token Monitor each pick one of three: ⏸️ **Off**: it doesn't run. 👀 **Watch**: it finds and checks tokens and notes what it *would* buy, but never buys. Each pick is then followed as if bought, with the same sell rules, so you get an **Avg return** for them on the overview and every pick on the website, and can see whether Live would have paid before spending anything. 💰 **Live**: it buys. So one can buy while the other only watches. A new install starts with New on Watch and Trending Off. Every change asks you to confirm in a popup, and Live needs `PRIVATE_KEY`.
- **Owner only.** On its own, the website has one password, yours. Five wrong tries lock it for 15 minutes. Inside a host, only someone logged in to the host gets in.
- **My Devices.** On its own, every login is a device, named from its browser, listed in **⚙️ Settings → My Devices**: rename this one, log out any other (its fingerprint and notifications go with it), or **Log Out All** the others. **Fingerprint Login** turns on per device, and the login page then offers **Log In with Fingerprint**; the fingerprint never leaves the device. With `PUSH_KEY` set, **Notifications** turns on per device too, and alerts are pushed to it (on an iPhone, once the site is added to the Home Screen). After logging in on a new phone, one **Set Up This Device** popup offers whichever of the two it can do, once. Inside a host, the host's own login, devices, fingerprint and notifications are used instead, and My Devices links to the host's page.
- **Your key stays yours.** It's read from your environment, used to sign your own transactions, and never printed, stored or sent anywhere else.
- **Cautious defaults:** 0.001 ETH per buy, at most 3 positions, 5% slippage, and Trending off.
- **Balance floor.** If the wallet falls below the minimum balance (0.01 ETH by default) while a monitor is on Live, the health check switches it to Watch and alerts you. In Watch the balance only shows on the Health page, because nothing is bought.
- **Its own health check.** Every `health_check_interval` minutes, while either monitor is on Watch or Live, it checks the RPCs, the wallet balance, the database (size, read-only, offline) and the pairs feed. It alerts once when something breaks, once more when it's fixed, and once more if it's still broken after 12 hours. When the database nears `db_cleanup_mb` it quietly clears the archive first. The ⚠️ triangle at the top of every page opens **Health**, which shows the same check whenever you want; it turns yellow while the last check found a problem. The ⚙️ cog beside it opens **Settings**.
- **Open positions are looked after.** While either monitor is on Watch or Live, the sell monitor keeps working on your stop-loss, take-profit and the other sell rules for every open position, whichever monitor bought it. Changing a mode with open positions reminds you what happens to them; only both monitors Off stops selling.

## What it connects to

There's no telemetry: nothing is sent to the authors. The scanner itself talks to:

- **Your RPC nodes** (Alchemy or Ankr if you give it keys, otherwise public nodes), to read the chain, check your balance and send your own transactions.
- **GeckoTerminal**, for pool prices and momentum, and **GoPlus** and **honeypot.is**, for token safety checks. These are sent token and pool addresses, never your wallet or key.
- **Your MySQL database**, where everything it remembers is kept.

## Run it on its own

You need Python 3.12+ and a MySQL database.

```bash
pip install crypto-scanner-bot
python -m crypto_scanner password
python -m crypto_scanner
```

The first command asks for a password (10 characters or more) and prints the `PASSWORD_HASH=` line to put in your settings. For phone notifications, `python -m crypto_scanner push-key` prints a `PUSH_KEY=` line too. Run the scanner from a folder with a `.env` file holding the settings below; [.env.example](.env.example) is a starting point. The website is then at `http://localhost:8080/scanner` (set `PORT` for another port; Heroku sets it for you).

To look around before anything runs, set `MODE=off` first: both monitors start ⏸️ Off for that run, whatever modes are saved.

Behind a proxy, the site reads `X-Forwarded-Proto` to tell it's on HTTPS, so its login cookie is only sent over HTTPS. Heroku and most proxies set it. Put it on HTTPS before you use it from anywhere but your own computer.

## Settings

| Setting | Environment variable | Purpose |
|---|---|---|
| `password_hash` | `PASSWORD_HASH` | Required on its own. Made by `python -m crypto_scanner password`; never the password itself |
| `secret_key` | `SECRET_KEY` | Required. A long random value that signs the login cookie and forms, such as the output of `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Changing it logs you out |
| `push_key` | `PUSH_KEY` | Optional, on its own. Turns on phone notifications: a private key that signs them, made by `python -m crypto_scanner push-key`. Keep it secret; changing it means devices have to allow notifications again |
| `db_url` | `DB_URL` | Required. `mysql://user:pass@host:3306/db`. Tables are created on first start: `tokens`, `positions`, `scanner_settings` (settings, and on its own the owner's devices, fingerprint keys and notification sign-ups) and `scanner_alerts` |
| `wallet_address` | `WALLET_ADDRESS` | Required. The wallet it watches and trades from |
| `private_key` | `PRIVATE_KEY` | Only to trade. Without it the scanner can't go Live |
| `alchemy_api_key`, `ankr_api_key` | `ALCHEMY_API_KEY`, `ANKR_API_KEY` | Optional RPC keys, tried before the public nodes |
| `timezone` | `TIMEZONE` | Default `Europe/London` |
| | `SENTRY_DSN` (standalone) | Optional error reporting when run on its own |
| `mode` | `MODE` | `off` or `watch` to cap both monitors at that mode for this run only, without changing the saved modes. A host passes `mode="off"` for local runs |
| `db_dashboard_url` | `DB_DASHBOARD_URL` | Optional web page for your database, such as its Heroku resources page. Database health alerts link to it. Never put `DB_URL` here: it holds the password |

Trading limits, audit thresholds, sell rules and schedules are changed on the website under **⚙️ Settings** and saved in `scanner_settings`.

Upgrading from 2.x: remove `BOT_TOKEN`, `OWNER_ID`, `ALERTS_CHAT_ID` and `WEBSITE_URL`, and add `SECRET_KEY` (and `PASSWORD_HASH` on its own). Your saved settings, tokens and positions carry over. Upgrading from 1.0 or 1.1: start 1.2 once first.

## Use it inside another website

```python
from crypto_scanner import add_web_routes, start_scanner, stop_scanner

add_web_routes(app)  # the host's aiohttp app, before it starts
await start_scanner(
    "SCANNER_",
    signed_in=lambda request: is_logged_in(request),
    login_url="/login",
    notify=send_to_phone,
    home_url="/",
    home_name="My Site",
    devices_url="/settings",
)
...
await stop_scanner()
```

Inside a host, pass `env_prefix` (here `"SCANNER_"`) so the scanner reads its settings as `SCANNER_DB_URL`, `SCANNER_WALLET_ADDRESS` and so on, never clashing with the host's own. Any setting can also be passed as a keyword instead of an environment variable. A host can also pass:

- `signed_in`: a function of the request (plain or async) that says whether the owner is logged in to the host. The scanner then uses the host's login instead of its own password, so no `PASSWORD_HASH` is needed, and anyone not logged in is sent to `login_url`.
- `notify`: a function (plain or async) called with each alert as plain text, as well as it going under Recent Alerts on the Health page (at `/scanner/health#alerts`, a good place for a notification to open). The scanner then pushes nothing itself.
- `home_url` and `home_name`: the host's home page and name, such as `"/"` and `"yarco"`, for a **‹ yarco** link back at the top of every page.
- `devices_url`: the host's page for devices and fingerprint login, linked from the scanner's Settings.

The host can also use:

- `add_web_routes(app, prefix="/scanner")` adds the website to the host's `aiohttp` app; pass `prefix=` to move it.
- `crypto_tile(prefix="/scanner")` returns a tile for the host's home page that opens the scanner: `{"title": "Crypto", "sub": "Scanner and balances", "href": "/scanner/"}`.
- `await crypto_today()` returns a few lines for the host's daily briefing: the wallet's balance always, and while a monitor is on, the monitors' modes, how many positions are open and the last 24 hours (Live, and Watch & Beta). Each line is plain text, or `(text, "warn")` for one that needs a look.
- `scanner_health()` returns the RPC, wallet and monitor status as text, plus its alerts, so a host can show them in its own health check if it wants. It only reads: it never changes settings or cleans the database.
- `scanner_modes()` returns each monitor's mode for this run, such as `{"new": "watch", "trending": "off"}`, so a host can tell whether the scanner is doing anything.

## Development

```bash
pip install -e ".[dev]"
pre-commit install
pytest
```

`pre-commit` runs Ruff, mypy and a file-size check. See [CONTRIBUTING.md](CONTRIBUTING.md) for where things go and how releases work, and [SECURITY.md](SECURITY.md) to report a security problem privately.

## Licence

[MIT](LICENSE).
