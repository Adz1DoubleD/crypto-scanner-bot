import re
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import crypto_scanner.auth as auth
import crypto_scanner.controls as controls
import crypto_scanner.devices as devices
import crypto_scanner.overview as overview
import crypto_scanner.passkeys as passkeys
import crypto_scanner.phone as phone
import crypto_scanner.status as status_page
import crypto_scanner.views as views
from crypto_scanner import add_web_routes
from crypto_scanner.charts import bars, chart
from crypto_scanner.settings import ACCESS, SETTINGS

PASSWORD = "right horse battery"
WHEN = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)


def position(row_id, status, pnl, spent=None, back=None):
    return {
        "id": row_id,
        "symbol": f"T{row_id}",
        "status": status,
        "pnl_percent": pnl,
        "peak_pnl_percent": max(pnl, 0),
        "liq_drift_percent": 0,
        "eth_spent": spent,
        "eth_received": back,
        "tracked_at": WHEN,
        "last_updated": WHEN,
        "network": "Base",
        "pool_key": None,
        "target_address": "0xToken",
        "pair_address": "0xPool",
        "entry_price_eth": 1,
        "current_price_eth": 2,
        "entry_liq_eth": 3,
        "current_liq_eth": 4,
        "entry_sec_status": "clear",
        "current_sec_status": "clear",
        "is_renounced": True,
        "buy_tax": None,
        "sell_tax": None,
        "buy_tx": "0xBuy",
        "sell_tx": None,
    }


MONITOR = {
    "checked": 10,
    "rejected": 6,
    "picks": 1,
    "watch_open": 0,
    "bought": 2,
    "closed": 2,
    "avg_pnl": 5.0,
    "wins": 1,
    "eth_pnl": 0.001,
    "eth_counted": 2,
    "would_closed": 1,
    "would_avg": 12.0,
    "would_wins": 1,
}


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setattr(SETTINGS, "password_hash", auth.hash_password(PASSWORD))
    monkeypatch.setattr(SETTINGS, "wallet_address", "0xWallet")
    monkeypatch.setattr(auth, "FAILS", [])

    async def access_save(name, rows):
        ACCESS[name] = rows

    for module in (devices, passkeys, phone):
        monkeypatch.setattr(module, "access_save", access_save)
    stats = {
        "active_positions": 1,
        **MONITOR,
    }
    monkeypatch.setattr(
        overview,
        "tokens_get_stats",
        AsyncMock(return_value=(stats, {"found_at": WHEN}, None)),
    )
    listed = AsyncMock(
        return_value=[
            position(1, "completed", 40.0, 0.001, 0.0014),
            position(2, "completed", -30.0, 0.001, 0.0007),
            position(3, "paper-closed", 12.0),
        ]
    )
    monkeypatch.setattr(views, "positions_list", listed)
    monkeypatch.setattr(overview, "positions_list", listed)
    monkeypatch.setattr(overview, "fetch_eth_usd_price", AsyncMock(return_value=3000.0))
    monkeypatch.setattr(views, "get_neighbours", AsyncMock(return_value=(None, 2)))
    monkeypatch.setattr(
        controls,
        "tokens_get_by_status",
        AsyncMock(return_value=[position(4, "monitoring", 5.0)]),
    )
    monkeypatch.setattr(
        status_page,
        "wallet_balances",
        AsyncMock(
            return_value={
                "networks": [("Base", 0.25), ("Ethereum", None)],
                "total": 0.25,
                "eth_usd": 3000.0,
                "delta": 1.5,
                "since": "Sat 09:05",
            }
        ),
    )


@pytest.fixture
async def client(site):
    app = web.Application()
    add_web_routes(app)
    async with TestClient(TestServer(app)) as c:
        yield c


async def signed_in(client, password=PASSWORD):
    r = await client.post(
        "/scanner/login", data={"password": password}, allow_redirects=False
    )
    assert r.status == 302
    cookie = r.cookies["crypto_scanner_session"]
    client.session.cookie_jar.clear()
    return {"Cookie": f"crypto_scanner_session={cookie.value}"}


async def form_token(client, headers):
    page = await (await client.get("/scanner/settings", headers=headers)).text()
    return re.search(r"name='csrf' value='([0-9a-f]+)'", page).group(1)


async def test_pages_need_a_login(client):
    r = await client.get("/scanner/positions")
    text = await r.text()
    assert "<input type='password' name='password'" in text
    assert "Positions</h1>" not in text


async def test_a_wrong_password_is_refused_and_five_lock_it(client):
    for _ in range(5):
        r = await client.post("/scanner/login", data={"password": "nope"})
        assert "That password isn't right." in await r.text()

    r = await client.post("/scanner/login", data={"password": PASSWORD})

    assert "Too many wrong tries. Wait 15 minutes." in await r.text()


async def test_a_forged_session_is_not_trusted(client):
    text = await (
        await client.get(
            "/scanner/", headers={"Cookie": "crypto_scanner_session=owner.9999999999.0"}
        )
    ).text()
    assert "Log In</button>" in text


async def test_inside_a_host_the_hosts_login_decides(client, monkeypatch):
    allowed = {"yes": False}
    monkeypatch.setattr(SETTINGS, "signed_in", lambda request: allowed["yes"])
    monkeypatch.setattr(SETTINGS, "login_url", "/login")
    monkeypatch.setattr(SETTINGS, "home_url", "/")
    monkeypatch.setattr(SETTINGS, "home_name", "yarco")

    out = await client.get("/scanner/positions", allow_redirects=False)
    allowed["yes"] = True
    page = await (await client.get("/scanner/positions")).text()

    assert out.status == 302 and out.headers["Location"] == "/login"
    assert "Positions</h1>" in page and "Log Out" not in page
    assert (
        "<span class='brand'><a class='bar' href='/' aria-label='Back to yarco'" in page
    )


async def test_inside_a_host_each_browser_gets_its_own_form_token(client, monkeypatch):
    monkeypatch.setattr(SETTINGS, "signed_in", lambda request: True)
    monkeypatch.setattr(status_page, "clear_alerts", AsyncMock())
    first = await form_token(client, {})
    assert any(c.key == "scanner_form" for c in client.session.cookie_jar)
    ok = await client.post(
        "/scanner/alerts/clear", data={"csrf": first}, allow_redirects=False
    )

    client.session.cookie_jar.clear()
    second = await form_token(client, {})
    stolen = await client.post(
        "/scanner/alerts/clear", data={"csrf": first}, allow_redirects=False
    )

    assert ok.status == 302
    assert first != second and stolen.status == 403


async def test_unknown_pages_are_styled(client):
    headers = await signed_in(client)
    r = await client.get("/scanner/nothing-here", headers=headers)
    assert r.status == 404 and "<h1>Page Not Found</h1>" in await r.text()


async def test_the_triangle_turns_yellow_on_a_health_problem(client, monkeypatch):
    from crypto_scanner import jobs
    from crypto_scanner.settings import ACCESS

    monkeypatch.setitem(ACCESS, "alerts", [])
    headers = await signed_in(client)
    r = await client.get("/scanner/tokens", headers=headers)
    text = await r.text()
    assert "<a class='bar' href='/scanner/health' aria-label='Health'" in text
    assert "<a class='bar' href='/scanner/settings' aria-label='Settings'" in text
    assert ">Health</a>" not in text and ">Settings</a>" not in text
    assert "icon warn" not in text
    monkeypatch.setitem(jobs.REPORTED, "Low ETH", {"since": None, "reminded": False})
    r = await client.get("/scanner/tokens", headers=headers)
    text = await r.text()
    assert "aria-label='Health problems'" in text and "icon warn" in text


async def test_the_triangle_turns_yellow_while_alerts_are_kept(client, monkeypatch):
    from crypto_scanner.settings import ACCESS

    headers = await signed_in(client)
    monkeypatch.setitem(ACCESS, "alerts", [])
    text = await (await client.get("/scanner/tokens", headers=headers)).text()
    assert "icon warn" not in text
    monkeypatch.setitem(ACCESS, "alerts", [{"id": 1, "text": "Buy Failed"}])
    text = await (await client.get("/scanner/tokens", headers=headers)).text()
    assert "aria-label='Health problems'" in text and "icon warn" in text


async def test_every_page_shows_loading_and_pull_to_refresh(client):
    headers = await signed_in(client)
    text = await (await client.get("/scanner/", headers=headers)).text()
    login = await (await client.get("/scanner/positions")).text()
    for page in (text, login):
        assert "bar.className = 'loading-bar'" in page
        assert "body.loading .loading-bar { opacity: 1; }" in page
        assert "REFRESH_ICON" not in page and 'pull.innerHTML = "<svg' in page


async def test_overview_switches_the_monitor_with_popups(client):
    from crypto_scanner.settings import OPTIONS

    OPTIONS.update(mode=1)
    headers = await signed_in(client)
    text = await (await client.get("/scanner/", headers=headers)).text()
    assert "<h2 id='monitors'>" in text and "Monitor</h2>" in text
    assert "data-confirm='Turn Token Monitor to Live?' data-yes='Go Live'" in text
    assert "data-confirm='Turn Token Monitor Off?' data-yes='Turn Off'" in text
    assert "Your 1 open position stop selling" in text
    assert text.count("class='small on' aria-pressed='true'") == 1
    assert "New Token Monitor" not in text and "Uniswap v4 Monitor" not in text

    after = await client.get("/scanner/?saved=mode", headers=headers)
    assert "Token Monitor: Watch. It finds and checks tokens" in (await after.text())


async def test_overview_shows_stats_and_charts(client):
    from crypto_scanner.settings import OPTIONS

    OPTIONS.update(mode=0)
    headers = await signed_in(client)
    r = await client.get("/scanner/?days=7", headers=headers)
    text = await r.text()
    assert r.status == 200
    assert (
        text.index("Balances</h2>")
        < text.index("Results So Far</h2>")
        < text.index("Monitor</h2>")
        < text.index("Activity</h2>")
        < text.index("Stats</h2>")
    )
    assert "<h3>Live</h3><div class='result up'>+5.0%</div>" in text
    assert "Avg return, 2 closed" in text
    assert "<h3>Watch</h3><div class='result up'>+12.0%</div>" in text
    assert "<h3>v4 Beta</h3>" not in text
    assert "<td>Open positions</td>" in text and "Monitoring" not in text
    assert "0.2500 ETH" in text and "$750.00" in text and "Connection error" in text
    assert "+1.50% since Sat 09:05" in text
    assert "v4 Beta" not in text and "Trending-only" not in text
    assert "<tr class='group'><th colspan='2'>Live</th></tr>" in text
    assert "<tr class='group'><th colspan='2'>Watch</th></tr>" in text
    assert "<tr><td>Picks</td><td class='num'>" in text
    assert "+0.00100000 ETH (+$3.00)" in text
    assert "leaving out gas and fees" in text
    assert "Closed positions are kept for 30 days" in text
    assert "<td>Checked</td>" in text and "<td>Found</td>" not in text
    assert "Live: Running P&amp;L (ETH)" in text
    assert "Watch: Return per Pick (%)" in text
    assert "href='/scanner/positions?group=watch&show=closed'" in text
    assert "Would have made" not in text.lower() and "Pretend" not in text
    assert text.count("<svg class='chart'") == 3
    assert "href='/scanner/?days=7#stats' class=on>7 Days" in text
    assert "<div class='grid two'>" in text
    assert "<h2 id='stats'>" in text
    assert "Next Sell" not in text
    assert "⏸" not in text and "(--)" not in text


async def test_positions_has_live_and_watch(client):
    headers = await signed_in(client)
    text = await (await client.get("/scanner/positions", headers=headers)).text()
    views.positions_list.assert_awaited_with(("monitoring",))
    assert "ETH in / out" in text and "Real positions" in text
    assert "group=live&show=open' class=on>Live" in text
    assert ">Watch</a>" in text and ">v4 Beta</a>" not in text

    text = await (
        await client.get("/scanner/positions?group=watch&show=closed", headers=headers)
    ).text()
    views.positions_list.assert_awaited_with(("paper-closed", "paper-removed"))
    assert "Not real money" in text and "ETH in / out" not in text
    assert "href='/scanner/positions/3'" in text and "Found by" not in text
    assert "<th>Closed</th>" in text and ">Peak</th>" not in text
    assert "<td title='" in text
    assert (await client.get("/scanner/watch", headers=headers)).status == 404


async def test_position_detail(client, monkeypatch):
    monkeypatch.setattr(
        views,
        "tokens_get_by_id",
        AsyncMock(return_value=position(5, "monitoring", 7.5, 0.001)),
    )
    headers = await signed_in(client)
    text = await (await client.get("/scanner/positions/5", headers=headers)).text()
    assert "$T5 #5" in text
    assert "+7.50%" in text
    assert "basescan.org/tx/0xBuy" in text
    assert "/scanner/positions/2'>Next<svg" in text
    assert ">Prev</a>" not in text
    assert "<td>Picked on</td><td>Not recorded</td>" in text
    assert "<td>Status</td><td>Open</td>" in text
    views.get_neighbours.assert_awaited_with(
        5, "positions", statuses=("monitoring", "completed", "removed")
    )


async def test_position_detail_shows_what_the_pick_was_made_on(client, monkeypatch):
    pick = position(5, "paper", 7.5, 0.001)
    pick["entry_signals"] = (
        '{"change_m5": 0.5, "change_h1": 5, "change_h24": -12.5, "volume_h1": 120000,'
        ' "buys_h1": 140, "sells_h1": 90, "liq_usd": 500000, "fdv_usd": 3000000}'
    )
    monkeypatch.setattr(views, "tokens_get_by_id", AsyncMock(return_value=pick))
    headers = await signed_in(client)
    text = await (await client.get("/scanner/positions/5", headers=headers)).text()
    assert (
        "<td>Picked on</td><td>5m +0.5% · 1h +5.0% · 24h -12.5% · "
        "1h volume $120,000 · 1h buys 140 / sells 90 · "
        "Liquidity $500,000 · FDV $3,000,000</td>"
    ) in text


async def test_a_missing_position_is_404(client, monkeypatch):
    monkeypatch.setattr(views, "tokens_get_by_id", AsyncMock(return_value=None))
    headers = await signed_in(client)
    r = await client.get("/scanner/positions/5", headers=headers)
    assert r.status == 404


async def test_tokens_shows_what_the_monitor_checked(client, monkeypatch):
    found = AsyncMock(
        return_value=[
            {
                "id": 8,
                "symbol": "<b>X</b>",
                "status": "whale",
                "found_at": WHEN,
            }
        ]
    )
    monkeypatch.setattr(views, "tokens_list", found)
    monkeypatch.setattr(
        views, "tokens_get_rejection_counts", AsyncMock(return_value={"whale": 4})
    )
    headers = await signed_in(client)
    text = await (
        await client.get("/scanner/tokens?status=rejected", headers=headers)
    ).text()
    assert len(found.await_args.args) == 1
    assert views.tokens_get_rejection_counts.await_args.args == ()
    assert "whale" in found.await_args.args[0]
    assert "&lt;b&gt;X&lt;/b&gt;" in text
    assert "Why Tokens Were Rejected" in text and "Big Holder: 4" in text
    assert ">Passed</a>" in text and ">Waiting</a>" not in text
    assert "New &amp; Trending" not in text and "Preview Buy" not in text


async def test_health_page(client, monkeypatch):
    monkeypatch.setattr(
        status_page,
        "scanner_health",
        AsyncMock(
            return_value={
                "alerts": ["🔥 *Base RPC*: all 2 nodes down"],
                "text": "🌐 *Web3*\n └ Base: 🔴 all down\n\n💰 *Wallet*\n └ ETH: 1",
                "db_problem": False,
            }
        ),
    )
    monkeypatch.setattr(
        status_page,
        "alerts_get",
        MagicMock(
            return_value=[
                {
                    "id": 7,
                    "sent_at": datetime(2026, 1, 2, 9, 30, tzinfo=timezone.utc),
                    "text": "⚠️ *Health Problem*\n\n• 🗄️ *Database*: read-only",
                    "links": [["Open Database Dashboard", "https://db.example/x"]],
                }
            ]
        ),
    )
    headers = await signed_in(client)
    text = await (await client.get("/scanner/health", headers=headers)).text()
    assert "<b>Base RPC</b>" in text
    assert text.count("class='card text'") == 2
    assert "<div class='heading' id='alerts'>" in text
    assert "<b>Health Problem</b>" in text and "href='https://db.example/x'" in text
    assert "action='/scanner/alerts/clear'" in text and ">Clear All</button>" in text
    assert "action='/scanner/alerts/7/remove'" in text
    assert "aria-label='Clear this one'>✕</button>" in text
    assert "data-confirm" not in text.split("id='alerts'")[1].split("<script")[0]
    assert text.index("id='alerts'") < text.index("class='card alert'")
    assert text.index("Health</h1>") < text.index("id='alerts'")


async def test_all_ok_is_hidden_while_alerts_are_kept(client, monkeypatch):
    monkeypatch.setattr(
        status_page,
        "scanner_health",
        AsyncMock(return_value={"alerts": [], "text": "", "db_problem": False}),
    )
    kept = MagicMock(
        return_value=[
            {
                "id": 1,
                "sent_at": datetime(2026, 1, 2, 9, 30, tzinfo=timezone.utc),
                "text": "⚠️ *Buy Failed*",
                "links": [],
            }
        ]
    )
    monkeypatch.setattr(status_page, "alerts_get", kept)
    headers = await signed_in(client)

    text = await (await client.get("/scanner/health", headers=headers)).text()
    assert "All OK" not in text and "<b>Buy Failed</b>" in text

    kept.return_value = []
    text = await (await client.get("/scanner/health", headers=headers)).text()
    assert "All OK" in text


async def test_health_shows_the_last_check_until_asked_again(client, monkeypatch):
    from datetime import timedelta

    from crypto_scanner import jobs

    fresh = AsyncMock(return_value={"alerts": [], "text": "Fresh", "db_problem": False})
    monkeypatch.setattr(status_page, "scanner_health", fresh)
    monkeypatch.setattr(status_page, "alerts_get", MagicMock(return_value=[]))
    jobs.LAST_HEALTH.update(
        report={"alerts": [], "text": "Saved", "db_problem": False},
        at=datetime.now(timezone.utc) - timedelta(minutes=30),
    )
    headers = await signed_in(client)

    saved = await (await client.get("/scanner/health", headers=headers)).text()
    assert "Saved" in saved and fresh.await_count == 0
    assert "<p class='muted'>Checked " in saved
    assert "href='/scanner/health?fresh=1'>Check Now</a>" in saved

    again = await (await client.get("/scanner/health?fresh=1", headers=headers)).text()
    assert "Fresh" in again and fresh.await_count == 1

    jobs.LAST_HEALTH["at"] = datetime.now(timezone.utc) - timedelta(hours=3)
    await client.get("/scanner/health", headers=headers)
    assert fresh.await_count == 2


async def test_clearing_alerts_empties_the_list(client, monkeypatch):
    cleared = AsyncMock()
    monkeypatch.setattr(status_page, "clear_alerts", cleared)
    monkeypatch.setattr(
        status_page,
        "scanner_health",
        AsyncMock(return_value={"alerts": [], "text": "", "db_problem": False}),
    )
    monkeypatch.setattr(status_page, "alerts_get", MagicMock(return_value=[]))
    headers = await signed_in(client)
    token = await form_token(client, headers)

    one = await client.post(
        "/scanner/alerts/7/remove", data={"csrf": token}, headers=headers
    )
    r = await client.post(
        "/scanner/alerts/clear", data={"csrf": token}, headers=headers
    )

    assert [c.args for c in cleared.await_args_list] == [(7,), (None,)]
    assert one.url.path == "/scanner/health"
    text = await r.text()
    assert "No alerts." in text
    assert text.index("All OK") < text.index("id='alerts'")
    assert (await client.get("/scanner/alerts", headers=headers)).status == 404


async def test_logout_needs_the_form_token(client):
    headers = await signed_in(client)
    r = await client.post(
        "/scanner/logout", data={"csrf": "x"}, headers=headers, allow_redirects=False
    )
    assert r.status == 403
    token = await form_token(client, headers)
    r = await client.post(
        "/scanner/logout", data={"csrf": token}, headers=headers, allow_redirects=False
    )
    assert r.status == 302


def test_column_chart_colours_by_sign():
    svg = chart([("a", 5.0), ("b", -3.0)], "columns")
    assert svg.count("var(--up)") == 2
    assert svg.count("var(--down)") == 2
    assert "<title>a</title>" in svg


def test_line_chart_labels_its_last_value():
    svg = chart([("a", 0.001), ("b", 0.0025)], "line", ("Mon", "Tue"))
    assert "+0.0025" in svg
    assert ">Mon<" in svg and ">Tue<" in svg


def test_bars_are_longest_first():
    svg = bars([("Low", 1), ("High", 9)])
    assert svg.index("High") < svg.index("Low")


@pytest.mark.parametrize(
    "mode,shown,hidden",
    [
        (2, "Live", "Watch"),
        (1, "Watch", "Live"),
    ],
)
async def test_overview_shows_only_the_mode_in_use(client, mode, shown, hidden):
    from crypto_scanner.settings import OPTIONS

    OPTIONS.update(mode=mode)
    headers = await signed_in(client)
    text = await (await client.get("/scanner/?days=7", headers=headers)).text()

    assert f"<h3>{shown}</h3>" in text and f"<h3>{hidden}</h3>" not in text
    assert f"<tr class='group'><th colspan='2'>{shown}</th></tr>" in text
    assert f"<tr class='group'><th colspan='2'>{hidden}</th></tr>" not in text
    assert f"{hidden}: Return per" not in text and f"{shown}: " in text
    assert "<div class='grid one'>" in text
    assert "<td>Sell Monitor</td>" in text
