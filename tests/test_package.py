import pytest

import crypto_scanner


def test_package_has_a_version():
    assert crypto_scanner.__version__


@pytest.mark.parametrize(
    "mode,expected",
    [(2, {"trending": "live"}), (1, {"trending": "watch"}), (0, {"trending": "off"})],
)
def test_scanner_modes_says_what_the_monitor_is_doing(mode, expected):
    from crypto_scanner import scanner_modes
    from crypto_scanner.settings import OPTIONS

    OPTIONS.update(trending_mode=mode)

    assert scanner_modes() == expected


def test_public_functions_are_documented_and_typed():
    import inspect

    import crypto_scanner

    for name in crypto_scanner.__all__:
        if name == "__version__":
            continue
        func = getattr(crypto_scanner, name)
        assert inspect.getdoc(func), name
        assert (
            inspect.signature(func).return_annotation is not inspect.Signature.empty
        ), name


WALLET = {
    "networks": [("Base", 0.25), ("Ethereum", None)],
    "total": 0.25,
    "eth_usd": 3000.0,
    "delta": 1.5,
}


def monitor(**figures):
    return {
        "bought": 0,
        "closed": 0,
        "eth_pnl": 0.0,
        "would_closed": 0,
        "would_avg": 0.0,
        **figures,
    }


@pytest.mark.asyncio
async def test_crypto_today_is_just_the_balance_with_the_monitors_off(monkeypatch):
    from unittest.mock import AsyncMock

    from crypto_scanner import crypto_today, overview
    from crypto_scanner.settings import OPTIONS

    OPTIONS.update(trending_mode=0)
    monkeypatch.setattr(overview, "wallet_balances", AsyncMock(return_value=WALLET))
    stats = AsyncMock()
    monkeypatch.setattr(overview, "tokens_get_stats", stats)

    assert await crypto_today() == [
        "Wallet 0.2500 ETH ($750.00), +1.50% in the last 24 hours",
        ("Couldn't read the wallet on Ethereum", "warn"),
    ]
    stats.assert_not_awaited()


@pytest.mark.asyncio
async def test_crypto_today_adds_the_monitors_and_last_24_hours(monkeypatch):
    from unittest.mock import AsyncMock

    from crypto_scanner import crypto_today, overview
    from crypto_scanner.settings import OPTIONS

    OPTIONS.update(trending_mode=2)
    monkeypatch.setattr(overview, "wallet_balances", AsyncMock(return_value=WALLET))
    stats = {
        "active_positions": 2,
        "monitors": {
            "new": monitor(),
            "trending": monitor(
                bought=3, closed=1, eth_pnl=0.0004, would_closed=4, would_avg=-12.5
            ),
            "v4": monitor(),
        },
    }
    monkeypatch.setattr(
        overview, "tokens_get_stats", AsyncMock(return_value=(stats, None, None, None))
    )

    assert (await crypto_today())[2:] == [
        "Trending Token Monitor: Live · 2 open",
        "Live, last 24 hours: 3 bought, 1 sold, P&L +0.000400 ETH",
        "Watch, last 24 hours: 4 closed, avg return -12.5%",
    ]
