from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from test_web import client, form_token, position, signed_in, site  # noqa: F401

import crypto_scanner.web.controls as controls
import crypto_scanner.web.views as views
from crypto_scanner.settings import OPTIONS, SETTINGS

WHEN = datetime(2026, 12, 15, 9, tzinfo=timezone.utc)


@pytest.fixture
def saved(monkeypatch):
    changes = []

    async def option_set(name, value):
        changes.append((name, value))
        OPTIONS[name] = value
        return value

    monkeypatch.setattr(controls, "option_set", option_set)
    monkeypatch.setattr(controls.jobs, "apply_modes", MagicMock())
    monkeypatch.setattr(controls.jobs, "apply_interval", MagicMock())
    monkeypatch.setattr(
        controls, "tokens_get_by_status", AsyncMock(return_value=[{"id": 1}])
    )
    return changes


async def post(client, path, data):  # noqa: F811
    headers = await signed_in(client)
    token = await form_token(client, headers)
    return await client.post(
        f"/scanner/{path}", data={"csrf": token, **data}, headers=headers
    )


async def test_settings_lists_every_group_and_the_data_tools(client, saved):  # noqa: F811
    OPTIONS["new_mode"] = 1
    headers = await signed_in(client)
    text = await (await client.get("/scanner/settings", headers=headers)).text()

    for title in ("Alerts", "Trading", "Token Audit", "Selling", "Data"):
        assert title in text
    assert "Turn New Token Monitor" not in text and "Monitors &amp;" not in text
    assert "data-confirm='Clear all tokens?' data-yes='Clear All Tokens'" in text
    assert "class='small danger'>Clear</button>" in text
    assert "href='/scanner/export/positions'>Download</a>" in text
    assert "value='0.001'" in text
    assert "data-pick='dark'" in text and "localStorage.getItem('theme')" in text


async def test_a_mode_change_restarts_the_jobs_and_says_what_it_means(
    client,  # noqa: F811
    saved,
):
    OPTIONS.update(new_mode=2, trending_mode=0)
    headers = await signed_in(client)
    token = await form_token(client, headers)

    r = await client.post(
        "/scanner/settings",
        data={"csrf": token, "name": "new_mode", "value": "0"},
        headers=headers,
        allow_redirects=False,
    )

    assert saved == [("new_mode", 0)]
    controls.jobs.apply_modes.assert_called_once()
    assert r.headers["Location"] == "/scanner/?saved=new_mode#monitors"


async def test_live_needs_the_private_key(client, saved, monkeypatch):  # noqa: F811
    monkeypatch.setattr(SETTINGS, "private_key", None)

    r = await post(client, "settings", {"name": "trending_mode", "value": "2"})

    assert r.status == 400 and saved == []
    assert "Live needs the wallet&#x27;s private key" in await r.text()


async def test_a_number_is_checked_against_its_limits(client, saved):  # noqa: F811
    bad = await post(client, "settings", {"name": "max_positions", "value": "80"})
    good = await post(
        client, "settings", {"name": "new_monitor_interval", "value": "7"}
    )

    assert "Max Positions must be between 1 and 50." in await bad.text()
    assert saved == [("new_monitor_interval", 7.0)]
    controls.jobs.apply_interval.assert_called_once_with("new_monitor_interval", 7.0)
    assert "New Token Monitor saved." in await good.text()


async def test_alert_switches_turn_on_and_off(client, saved):  # noqa: F811
    await post(client, "settings", {"name": "watch_alerts_enabled", "value": "1"})

    assert saved == [("watch_alerts_enabled", 1)]


async def test_selling_a_position_records_the_trade(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        controls,
        "tokens_get_by_id",
        AsyncMock(return_value=position(5, "monitoring", 7.5, 0.001)),
    )
    monkeypatch.setattr(
        controls, "execute_sell", AsyncMock(return_value=("0xSell", None))
    )
    monkeypatch.setattr(controls, "trade_result", AsyncMock(return_value={"pnl": 12.5}))
    done = AsyncMock()
    monkeypatch.setattr(controls, "tokens_mark_completed", done)

    text = await (await post(client, "positions/5/sell", {})).text()

    assert "<b>Sold</b> T5 (+12.50%)" in text
    done.assert_awaited_once_with("0xToken", sell_tx="0xSell", pnl=12.5)


async def test_a_closed_position_cant_be_sold(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        controls,
        "tokens_get_by_id",
        AsyncMock(return_value=position(5, "completed", 7.5, 0.001)),
    )

    r = await post(client, "positions/5/sell", {})

    assert r.status == 404


async def test_an_open_position_offers_sell_and_remove(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        views,
        "tokens_get_by_id",
        AsyncMock(return_value=position(5, "monitoring", 7.5, 0.001)),
    )
    headers = await signed_in(client)

    text = await (await client.get("/scanner/positions/5", headers=headers)).text()

    assert "data-confirm='Sell $T5?' data-yes='Sell'" in text
    assert "data-confirm='Remove $T5?' data-yes='Remove'" in text


async def test_sell_all_and_buy(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(controls, "run_sell_all", AsyncMock(return_value="✅ *Sold* 2"))
    token = {"id": 8, "symbol": "NEW", "source": "new", "status": "awaiting"}
    monkeypatch.setattr(controls, "tokens_get_by_id", AsyncMock(return_value=token))
    audit = AsyncMock(return_value="🛒 Bought $NEW")
    monkeypatch.setattr(controls, "audit_pair", audit)

    sold = await (await post(client, "positions/sell-all", {})).text()
    preview = await (await post(client, "tokens/8/preview", {})).text()
    bought = await (await post(client, "tokens/8/buy", {})).text()

    assert "<b>Sold</b> 2" in sold
    assert "Preview Buy: $NEW" in preview and "data-confirm='Buy $NEW?'" in preview
    assert "Bought $NEW" in bought
    assert [c.kwargs for c in audit.await_args_list] == [
        {"preview": True, "force_buy": False},
        {"preview": False, "force_buy": True},
    ]


async def test_remove_clear_and_export(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        controls,
        "tokens_get_by_id",
        AsyncMock(return_value={"target_address": "0xGone"}),
    )
    done, archive, reset = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(controls, "tokens_mark_completed", done)
    monkeypatch.setattr(controls, "clear_archive", archive)
    monkeypatch.setattr(controls, "tokens_reset_db", reset)
    monkeypatch.setattr(
        controls,
        "tokens_get_by_status",
        AsyncMock(return_value=[{"id": 1, "symbol": "A"}]),
    )

    removed = await post(client, "tokens/3/remove", {})
    cleared = await post(client, "clear/archive", {})
    headers = await signed_in(client)
    csv = await client.get("/scanner/export/tokens", headers=headers)

    done.assert_awaited_once_with("0xGone")
    assert removed.url.path == "/scanner/tokens"
    archive.assert_awaited_once()
    reset.assert_not_awaited()
    assert "Archive cleared." in await cleared.text()
    assert csv.headers["Content-Type"].startswith("text/csv")
    assert (await csv.read()).decode("utf-8-sig") == "id,symbol\r\n1,A\r\n"


async def test_alerts_show_newest_first_with_their_links(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        controls,
        "alerts_get",
        AsyncMock(
            return_value=[
                {
                    "sent_at": WHEN,
                    "text": "💰 *Sell*\n └ $A",
                    "links": [["A Chart", "https://dexscreener.com/base/0xp"]],
                }
            ]
        ),
    )
    headers = await signed_in(client)

    text = await (await client.get("/scanner/alerts", headers=headers)).text()

    assert "<b>Sell</b>" in text
    assert "href='https://dexscreener.com/base/0xp'" in text and ">A Chart</a>" in text


async def test_no_alerts_says_so(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(controls, "alerts_get", AsyncMock(return_value=[]))
    headers = await signed_in(client)

    text = await (await client.get("/scanner/alerts", headers=headers)).text()

    assert "No alerts yet." in text
