from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

import crypto_scanner.health as health
from crypto_scanner.settings import OPTIONS


@pytest.fixture
def database(monkeypatch, make_cursor, patch_session):
    def setup(mb=1.0, grants="GRANT ALL PRIVILEGES ON `db`.* TO `u`", error=None):
        monkeypatch.setattr(
            health, "db_total_mb", AsyncMock(return_value=mb, side_effect=error)
        )
        patch_session(health, make_cursor(fetchall=[[{"Grants": grants}]]))

    setup()
    return setup


@pytest.fixture
def chain(monkeypatch, database):
    monkeypatch.setattr(health, "tokens_get_by_status", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        health, "STARTED_AT", datetime.now(timezone.utc) - timedelta(days=1)
    )
    monkeypatch.setattr(
        health,
        "MONITOR_RUN",
        {"at": datetime.now(timezone.utc), "fetched": 120, "error": None},
    )

    def setup(rpcs=((["A 🟢 5ms"], []),), balances=(0.5,)):
        monkeypatch.setattr(
            health, "NETWORKS", {f"Net{i}": {} for i in range(len(balances))}
        )
        monkeypatch.setattr(
            health,
            "get_w3_service",
            AsyncMock(side_effect=list(rpcs) * len(balances)),
        )
        monkeypatch.setattr(
            health,
            "fetch_network_bal",
            AsyncMock(side_effect=[(f"Net{i}", b) for i, b in enumerate(balances)]),
        )

    return setup


@pytest.mark.asyncio
async def test_all_well(chain):
    chain()

    report = await health.scanner_health()

    assert report["alerts"] == []
    assert report["low_eth"] is False
    assert report["eth"] == 0.5
    assert "Net0: 🟢 1/1 up" in report["text"]
    assert "New:" not in report["text"]
    assert "📈 Token Monitor: Live" in report["text"]


@pytest.mark.asyncio
async def test_low_eth_is_flagged_only_while_a_monitor_is_live(chain):
    chain(balances=(0.001,))
    report = await health.scanner_health()
    assert report["low_eth"] is True
    assert any("Low ETH Balance" in a for a in report["alerts"])

    OPTIONS.update(mode=1)
    chain(balances=(0.001,))
    report = await health.scanner_health()
    assert report["low_eth"] is False


@pytest.mark.asyncio
async def test_unknown_balance_is_not_treated_as_low(chain):
    chain(balances=(None,))

    report = await health.scanner_health()

    assert report["low_eth"] is False
    assert report["eth"] is None
    assert any("ETH Balance Unknown" in a for a in report["alerts"])


@pytest.mark.asyncio
async def test_an_rpc_outage_is_reported(chain):
    chain(rpcs=((["A ❌ Timeout", "B ❌ Offline"], ["A ❌ Timeout", "B ❌ Offline"]),))

    report = await health.scanner_health()

    assert "🔥 *Net0 RPC*: all 2 nodes down" in report["alerts"]
    assert not any("New Tokens" in a for a in report["alerts"])


@pytest.mark.asyncio
async def test_watch_only_is_shown(chain):
    OPTIONS.update(mode=1)
    chain()

    text = (await health.scanner_health())["text"]
    assert "📈 Token Monitor: Watch" in text


@pytest.mark.asyncio
async def test_checking_health_never_cleans_the_database(monkeypatch, chain):
    chain()
    clear = AsyncMock()
    monkeypatch.setattr(health, "clear_archive", clear, raising=False)
    OPTIONS["db_cleanup_mb"] = 0.0001

    report = await health.scanner_health()

    clear.assert_not_awaited()
    assert "💰 *Wallet*\n └ ETH: 0.5000" in report["text"]


@pytest.mark.asyncio
async def test_watch_only_never_alerts_about_eth(chain):
    OPTIONS.update(mode=1)
    chain(balances=(0.001,))

    report = await health.scanner_health()

    assert report["low_eth"] is False
    assert not any("ETH" in a for a in report["alerts"])
    assert "ETH: 0.0010" in report["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs,line,alert",
    [
        ({}, "🟢 1.00 MB", None),
        ({"mb": 4.2}, "🟡 4.20 MB", "still over the 4 MB clean-up level"),
        (
            {"grants": "GRANT SELECT ON `db`.* TO `u`"},
            "🔴 Read-only (1.00 MB)",
            "read-only",
        ),
        ({"error": RuntimeError("gone")}, "🔴 Offline", "connection failed"),
    ],
    ids=["fine", "still-too-big", "read-only", "offline"],
)
async def test_the_database_is_checked(chain, database, kwargs, line, alert):
    chain()
    database(**kwargs)

    report = await health.scanner_health()

    assert f"🗄️ *Database*\n └ {line}" in report["text"]
    assert report["db_problem"] is (alert is not None)
    if alert:
        assert any(alert in a for a in report["alerts"])
    else:
        assert report["alerts"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "run,alert",
    [
        ({"at": "now", "fetched": 120, "error": None}, None),
        (
            {"at": "now", "fetched": 0, "error": "fetch failed (status 429)"},
            "pool list failed (fetch failed (status 429))",
        ),
        ({"at": "now", "fetched": 0, "error": None}, "the pool list came back empty"),
        ({"at": "old", "fetched": 120, "error": None}, "hasn't run since "),
        ({}, "hasn't run since start-up, due every 60 min"),
    ],
    ids=["fine", "fetch-failed", "empty", "stale", "never-ran"],
)
async def test_the_token_monitor_is_checked(chain, monkeypatch, run, alert):
    now = datetime.now(timezone.utc)
    if run:
        run = {**run, "at": now if run["at"] == "now" else now - timedelta(hours=3)}
    monkeypatch.setattr(health, "MONITOR_RUN", run)
    OPTIONS.update(mode=1, token_monitor_interval=60)
    chain()

    alerts = [
        a for a in (await health.scanner_health())["alerts"] if "*Token Monitor*" in a
    ]

    assert len(alerts) == (1 if alert else 0)
    assert all(a.startswith(f"📈 *Token Monitor*: {alert}") for a in alerts)


@pytest.mark.asyncio
async def test_the_token_monitor_is_not_checked_when_off(chain, monkeypatch):
    monkeypatch.setattr(health, "MONITOR_RUN", {})
    OPTIONS["mode"] = 0
    chain()

    assert not any(
        "*Token Monitor*" in a for a in (await health.scanner_health())["alerts"]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, sentry",
    [(ConnectionError("All RPC endpoints failed"), False), (KeyError("rpc"), True)],
    ids=["rpc-down", "our-bug"],
)
async def test_a_balance_that_cant_be_read_reports_only_bugs(
    chain, monkeypatch, error, sentry
):
    chain()
    reported = MagicMock()
    monkeypatch.setattr(health, "fetch_network_bal", AsyncMock(side_effect=error))
    monkeypatch.setattr(health.sentry_sdk, "capture_exception", reported)

    report = await health.scanner_health()

    assert report["eth"] is None
    assert reported.called is sentry


@pytest.mark.asyncio
async def test_a_position_without_an_entry_price_is_flagged(chain, monkeypatch):
    monkeypatch.setattr(
        health,
        "tokens_get_by_status",
        AsyncMock(
            return_value=[
                {"status": "monitoring", "symbol": "NOPE", "entry_price_eth": None},
                {"status": "paper", "symbol": "FINE", "entry_price_eth": 0.001},
                {"status": "completed", "symbol": "OLD", "entry_price_eth": None},
            ]
        ),
    )
    chain()

    report = await health.scanner_health()

    assert [a for a in report["alerts"] if "Not Followed" in a] == [
        "⚠️ *Not Followed*: $NOPE has no entry price, so its stop-loss and "
        "take-profit don't run. Sell or remove it."
    ]
    assert "Open positions: 1 · Watch picks open: 1" in report["text"]
