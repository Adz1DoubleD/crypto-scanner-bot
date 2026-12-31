# crypto-scanner-bot

A self-hosted crypto scanner (🤖 Crypto Scanner) with its own website. It watches the busiest pools on Base for tokens with strong momentum, checks them, and can buy and sell them from **your own wallet**. It runs on its own, or inside another `aiohttp` website.

> **Use at your own risk.** This is not financial advice. Trading small tokens is extremely risky: many drop fast, some are scams, and you can lose everything you put in. The software comes with no warranty (see [LICENSE](LICENSE)). Only use a separate wallet holding money you can afford to lose. You're responsible for your own trades, and for any tax or legal rules where you live.
>
> Not affiliated with Uniswap, Aerodrome, GoPlus, honeypot.is, GeckoTerminal, DEX Screener or any RPC provider.

**Status:** early work in progress. Formerly published as `pair-scanner-bot`. Up to 2.x it was a Telegram bot; from 3.0 everything is on its website.

## What it does

- **Finds tokens that are moving.** The Token Monitor reads the busiest pools on Base from GeckoTerminal (free, no key), plus GeckoTerminal's trending pools from the last hour: Uniswap V2, V3 and **V4**, and Aerodrome, both its classic pools and **Slipstream** (concentrated liquidity, where most of Base's trending tokens trade; the original and newest Slipstream factories, each through its own router, while pools from other Slipstream versions are skipped). It keeps pools priced against ETH (WETH, or native ETH on V4) with at least `min_liq_usd` of liquidity ($250k by default), a one-hour rise of at least `min_momentum_h1` (3%), a token worth no more than `max_fdv_usd` fully diluted ($25M by default; 0 turns it off, and a token GeckoTerminal has no figure for passes), so big established tokens like wrapped Bitcoin, which rarely move enough to reach take-profit, are left alone, and an age of at least `min_pool_age_hours` (24h). A token it has picked before can be picked again `repick_days` after that pick closed (3 days by default; 0 means never). Requests are spaced out to stay inside GeckoTerminal's free limit.
- **Checks each one before buying.** It reads the pool's real liquidity on-chain, contract security (GoPlus: a contract whose owner is hidden or can change balances is skipped as Risky Owner), taxes (a buy or sell tax over 10% is rejected), whether one wallet holds more than `max_top_holder_pct` of the supply, honeypot risk (honeypot.is), and whether a sale actually goes through, simulated against the chain with nothing sent. When honeypot.is doesn't know the pool or doesn't answer, the simulated sale decides. A Uniswap V4 pool is only looked at with no hook or a known launchpad hook (Clanker, Doppler), since a hook can block sales; its details are read from the chain, and its sale check is a simulated round trip (buy, then sell straight back through Uniswap's Universal Router) that fails if the token blocks transfers or more than a fifth is lost on the way.
- **Buys what passes,** when the monitor is on 💰 Live, up to your limits, through each exchange's own router (Uniswap's Universal Router on V4). The least it accepts is the quote less your slippage and the token's buy tax.
- **Judges every position by what a sale would really return.** Each minute it asks the exchange what selling would bring back and compares that with what the buy actually cost, so a thin pool's price can't fake a gain. If no quote comes back it falls back to the pool price, and if the pool can't be read at all it waits for the next check rather than act on it.
- **Sells half** once a position is up by `half_sell_percent` (30% by default; 0 turns it off). The rest then sells at break-even instead of the stop-loss, so a rug after that costs far less.
- **Sells** on take-profit, stop-loss, trailing stop (it starts once a position is up by `trailing_start_percent`, 20% by default, so gains are protected before take-profit), keep at least (once the trailing stop has started, it sells before the gain falls below `profit_floor_percent`, 1% by default; 0 turns it off), rug (liquidity drop), dead token (after `dead_token_hours`, 6h by default, its price and liquidity have moved less than `dead_token_threshold`, 2%, and it never rose that far), never up (after `never_up_hours`, 6h by default, it has never been up by `dead_token_threshold`; 0 turns it off), a honeypot appearing later, or once it has been held for `max_hold_hours` (24 by default; 0 turns it off), so a stuck position can't sit open for days. A sale allows for the token's sell tax on top of your slippage.
- **Alerts only when something needs you:** a buy that failed, a health problem (when it starts, if it's still there after 12 hours, and when it's fixed), and the monitor switched to Watch because the wallet ran low. Buys and sells aren't alerts: they're on Positions. Alerts go under **Recent Alerts** on the Health page (the last 200 are kept; ✕ clears one and **Clear All** the lot) and to your phone.
- **The website:** an Overview with the wallet's balances (on Base and Ethereum), Results So Far (average return), the monitor's mode and what runs next, then stats and charts of your running P&L, each sale's return and each Watch pick's return, showing only Live in Live mode, only Watch in Watch mode and both while Off; Positions in two groups, **Live** and **Watch**, each showing what it was picked on (the price moves over 5 minutes, 1 hour and 24 hours, the last hour's volume and buys and sells, liquidity and FDV); Tokens, with what was checked and why tokens were rejected; Health with the recent alerts; and Settings. Positions can be sold (one, or all at once) or removed. **⚙️ Settings → Data** downloads every token or position as a CSV file and clears the archive or every token. Anything that spends, sells or deletes asks first.

Tokens from the old New and v4 Beta monitors are removed when the scanner starts, along with the column that told them apart.

## Safety

- **One mode, set under Monitor on the Overview.** The 📈 Token Monitor is ⏸️ **Off**: it doesn't run. 👀 **Watch**: it finds and checks tokens and notes what it *would* buy, but never buys. It stops at Max Positions just as Live would, and each pick is then followed as if bought, with the same sell rules (its returns leave out gas and fees), so you get an **Avg return** for them on the Overview and every pick on the website, and can see whether Live would have paid before spending anything. 💰 **Live**: it buys. A new install starts Off. Every change asks you to confirm in a popup, and Live needs `PRIVATE_KEY`.
- **Owner only.** On its own, the website has one password, yours. Five wrong tries lock it for 15 minutes. Inside a host, only someone logged in to the host gets in.
- **My Devices.** On its own, every login is a device, named from its browser, listed in **⚙️ Settings → My Devices**: rename this one, log out any other (its fingerprint and notifications go with it), or **Log Out All** the others. **Fingerprint Login** turns on per device, and the login page then offers **Log In with Fingerprint**; the fingerprint never leaves the device. With `PUSH_KEY` set, **Notifications** turns on per device too, and alerts are pushed to it (on an iPhone, once the site is added to the Home Screen). After logging in on a new phone, one **Set Up This Device** popup offers whichever of the two it can do, once. Inside a host, the host's own login, devices, fingerprint and notifications are used instead, and My Devices links to the host's page.
- **Your key stays yours.** It's read from your environment, used to sign your own transactions, and never printed, stored or sent anywhere else.
- **Cautious defaults:** 0.001 ETH per buy, at most 3 positions, 5% slippage, and the monitor Off.
- **Balance floor.** If the wallet falls below the minimum balance (0.01 ETH by default) while the monitor is on Live, the health check switches it to Watch and alerts you. In Watch the balance only shows on the Health page, because nothing is bought.
- **Its own health check.** Every `health_check_interval` minutes, while the monitor is on Watch or Live, it checks the RPCs, the wallet balance, the database (size, read-only, offline) and the pool lists. It alerts once when something breaks, once more when it's fixed, and once more if it's still broken after 12 hours. Each check first removes tokens found and positions closed more than `keep_days` ago (30 by default; 0 keeps everything), so the database stays small; open positions are kept however old. If the database still nears `db_cleanup_mb` it quietly clears the archive too. The ⚠️ triangle at the top of every page opens **Health**, which shows the same check whenever you want; it turns yellow while the last check found a problem. The ⚙️ cog beside it opens **Settings**.
- **Open positions are looked after.** While the monitor is on Watch or Live, the sell monitor keeps working on your stop-loss, take-profit and the other sell rules for every open position. Changing the mode with open positions reminds you what happens to them; only Off stops selling.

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

To look around before anything runs, set `MODE=off` first: the monitor starts Off for that run, whatever modes are saved.

Behind a proxy, the site reads `X-Forwarded-Proto` to tell it's on HTTPS, so its login cookie is only sent over HTTPS. Heroku and most proxies set it. Put it on HTTPS before you use it from anywhere but your own computer.

## Settings

| Setting | Environment variable | Purpose |
|---|---|---|
| `password_hash` | `PASSWORD_HASH` | Required on its own. Made by `python -m crypto_scanner password`; never the password itself |
| `secret_key` | `SECRET_KEY` | Required. A long random value that signs the login cookie and forms, such as the output of `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Changing it logs you out |
| `push_key` | `PUSH_KEY` | Optional, on its own. Turns on phone notifications: a private key that signs them, made by `python -m crypto_scanner push-key`. Keep it secret; changing it means devices have to allow notifications again |
| `db_url` | `DB_URL` | Required. `mysql://user:pass@host:3306/db`. Tables are created on first start: `tokens`, `positions`, `scanner_settings` (settings, recent alerts, and on its own the owner's devices, fingerprint keys and notification sign-ups). An older `scanner_alerts` table is moved into `scanner_settings` and dropped |
| `wallet_address` | `WALLET_ADDRESS` | Required. The wallet it watches and trades from |
| `private_key` | `PRIVATE_KEY` | Only to trade. Without it the scanner can't go Live |
| `alchemy_api_key`, `ankr_api_key` | `ALCHEMY_API_KEY`, `ANKR_API_KEY` | Optional RPC keys, tried before the public nodes |
| `timezone` | `TIMEZONE` | Default `Europe/London` |
| | `SENTRY_DSN` (standalone) | Optional error reporting to Sentry when run on its own, tagged with the scanner's version. See [Errors](#errors) |
| `mode` | `MODE` | `off` or `watch` to cap the monitor at that mode for this run only, without changing the saved modes. A host passes `mode="off"` for local runs |
| `test_mode` | `TEST_MODE` | `true` (or `1`, `yes`, `on`) keeps the monitor Off for this run, like `MODE=off` |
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
- `crypto_tile(prefix="/scanner")` returns a tile for the host's home page that opens the scanner: `{"title": "Crypto", "sub": "Scanner and balances", "href": "/scanner/", "note": "2 alerts"}`. `note` is empty when no alerts are waiting on the Health page, so a host can light the tile while there are.
- `await crypto_today()` returns a few lines for the host's daily briefing: the wallet's balance always, and while the monitor is on, its mode, how many positions are open and the last 24 hours (Live and Watch). Each line is plain text, or `(text, "warn")` for one that needs a look.
- `scanner_health()` returns the RPC, wallet and monitor status as text, plus its alerts, so a host can show them in its own health check if it wants. It only reads: it never changes settings or cleans the database.
- `scanner_mode()` returns the Token Monitor's mode for this run, `"off"`, `"watch"` or `"live"`, so a host can tell whether the scanner is doing anything.

## Errors

The scanner's own bugs and database failures go to Sentry: on its own through `SENTRY_DSN`, inside a host through the host's Sentry. An outside service being down, slow, rate limited or answering with a server error (honeypot.is, GoPlus, GeckoTerminal, the RPC nodes, the push service) isn't a bug: it's logged as one warning line, the check counts as unknown as before, and the health check alerts when RPCs or the pool list keep failing. A trade the node refuses (such as a nonce or funds problem) still goes to Sentry.

## Development

```bash
pip install -e ".[dev]"
pre-commit install
pytest
```

`pre-commit` runs Ruff, mypy and a file-size check. See [CONTRIBUTING.md](CONTRIBUTING.md) for where things go and how releases work, and [SECURITY.md](SECURITY.md) to report a security problem privately.

## Licence

[MIT](LICENSE).
