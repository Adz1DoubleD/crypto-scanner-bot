from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from hexbytes import HexBytes

import crypto_scanner.w3.audit as w3_audit
from conftest import WETH, addr_word
from crypto_scanner.networks import (
    NETWORKS,
)


@pytest.fixture(autouse=True)
def no_pause_between_requests(monkeypatch):
    monkeypatch.setattr(w3_audit, "GECKO_PAUSE", 0)
    monkeypatch.setattr(w3_audit, "GECKO_RETRY", 0)


def gecko_pool(addr, base, quote, name):
    return {
        "attributes": {
            "address": addr,
            "name": name,
            "reserve_in_usd": "500000",
            "price_change_percentage": {"h1": "5"},
        },
        "relationships": {
            "base_token": {"data": {"id": f"base_{base}"}},
            "quote_token": {"data": {"id": f"base_{quote}"}},
        },
    }


def _make_pair_log(token0, token1, pair):
    data = HexBytes("0x" + addr_word(pair) + "00" * 31 + "01")
    return {
        "topics": [
            HexBytes("0x" + "de" * 32),
            HexBytes("0x" + addr_word(token0)),
            HexBytes("0x" + addr_word(token1)),
        ],
        "data": data,
    }


AERO_POOL_BLOCK = 16_034_121


AERO_POOL_ADDR = "0xac9640796fCD47eD9e84AE4ca9a25577F891f40E"


@pytest.mark.asyncio
async def test_fetch_candidates_keeps_only_weth_pairs(monkeypatch):
    weth = "0x4200000000000000000000000000000000000006"
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": weth}})

    def pool(addr, base, quote, name):
        return {
            "attributes": {
                "address": addr,
                "name": name,
                "reserve_in_usd": "500000",
                "price_change_percentage": {"h1": "5"},
            },
            "relationships": {
                "base_token": {"data": {"id": f"base_{base}"}},
                "quote_token": {"data": {"id": f"base_{quote}"}},
            },
        }

    monkeypatch.setattr(
        w3_audit,
        "fetch",
        AsyncMock(
            return_value={
                "data": [
                    pool("0xp1", "0xaaa", weth, "AAA / WETH"),
                    pool("0xp2", "0xbbb", "0xusdc", "BBB / USDC"),
                ]
            }
        ),
    )

    out, err = await w3_audit.fetch_candidates()

    assert err is None
    assert [c["symbol"] for c in out] == ["AAA"]
    assert out[0]["pair_addr"] == "0xp1"
    assert out[0]["fdv_usd"] == 0


@pytest.mark.asyncio
async def test_fetch_candidates_reads_the_tokens_fdv(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    pool = gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH")
    pool["attributes"]["fdv_usd"] = "1234567.8"
    monkeypatch.setattr(w3_audit, "fetch", AsyncMock(return_value={"data": [pool]}))

    out, _ = await w3_audit.fetch_candidates(pages=1)

    assert out[0]["fdv_usd"] == 1234567.8


@pytest.mark.asyncio
async def test_fetch_candidates_keeps_what_each_pick_would_be_made_on(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    pool = gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH")
    pool["attributes"].update(
        price_change_percentage={"m5": "0.5", "h1": "5", "h24": "-12.5"},
        volume_usd={"h1": "120000.4"},
        transactions={"h1": {"buys": 140, "sells": "90"}},
        fdv_usd="3000000",
    )
    bare = gecko_pool("0xp2", "0xbbb", WETH, "BBB / WETH")
    monkeypatch.setattr(
        w3_audit, "fetch", AsyncMock(return_value={"data": [pool, bare]})
    )

    out, _ = await w3_audit.fetch_candidates(pages=1)

    assert out[0]["signals"] == {
        "change_m5": 0.5,
        "change_h1": 5.0,
        "change_h24": -12.5,
        "volume_h1": 120000.4,
        "buys_h1": 140,
        "sells_h1": 90,
        "liq_usd": 500000.0,
        "fdv_usd": 3000000.0,
    }
    assert out[1]["signals"]["buys_h1"] == 0
    assert out[1]["signals"]["volume_h1"] == 0


@pytest.mark.asyncio
async def test_fetch_candidates_drops_a_creation_date_it_cant_read(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    dates = ["2024-01-01T00:00:00Z", "not a date", "2024-01-01T00:00:00", None]
    pools = []
    for i, created in enumerate(dates):
        pools.append(gecko_pool(f"0xp{i}", f"0xa{i}", WETH, f"A{i} / WETH"))
        pools[-1]["attributes"]["pool_created_at"] = created
    monkeypatch.setattr(w3_audit, "fetch", AsyncMock(return_value={"data": pools}))

    out, _ = await w3_audit.fetch_candidates(pages=1)

    assert [c["created_at"] for c in out] == [dates[0], None, None, None]


@pytest.mark.asyncio
async def test_fetch_candidates_reads_several_pages_and_dedupes(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    pages = {
        1: {"data": [gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH")]},
        2: {
            "data": [
                gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH"),
                gecko_pool("0xp2", "0xbbb", WETH, "BBB / WETH"),
            ]
        },
        3: {"data": [gecko_pool("0xp3", "0xccc", WETH, "CCC / WETH")]},
    }
    fetch = AsyncMock(
        side_effect=lambda url: (
            {"data": []} if "/dexes/" in url else pages[int(url.rsplit("=", 1)[1])]
        )
    )
    monkeypatch.setattr(w3_audit, "fetch", fetch)

    out, err = await w3_audit.fetch_candidates(pages=3)

    assert err is None
    assert fetch.await_count == 4
    assert [c["symbol"] for c in out] == ["AAA", "BBB", "CCC"]


@pytest.mark.asyncio
async def test_trending_comes_first_then_one_page_per_exchange(monkeypatch):
    monkeypatch.setattr(
        w3_audit,
        "NETWORKS",
        {"Base": {"weth": WETH, "gecko_dexes": ("uniswap-v2-base", "aerodrome-base")}},
    )
    urls = []

    async def fetch(url):
        urls.append(url.split("/networks/base/")[1])
        return {"data": [gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH")]}

    monkeypatch.setattr(w3_audit, "fetch", fetch)

    await w3_audit.fetch_candidates(pages=2)

    assert urls == [
        "trending_pools?duration=1h&page=1",
        "trending_pools?duration=1h&page=2",
        "dexes/uniswap-v2-base/pools?sort=h24_volume_usd_desc&page=1",
        "dexes/aerodrome-base/pools?sort=h24_volume_usd_desc&page=1",
    ]


@pytest.mark.asyncio
async def test_a_refused_request_is_tried_once_more(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    sleep = AsyncMock()
    monkeypatch.setattr(w3_audit.asyncio, "sleep", sleep)
    monkeypatch.setattr(w3_audit, "GECKO_RETRY", 30)
    fetch = AsyncMock(
        side_effect=[
            {"error": True, "status": 429},
            {"data": [gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH")]},
            {"data": []},
        ]
    )
    monkeypatch.setattr(w3_audit, "fetch", fetch)

    out, err = await w3_audit.fetch_candidates(pages=1)

    assert err is None
    assert [c["symbol"] for c in out] == ["AAA"]
    assert fetch.await_count == 3
    sleep.assert_any_await(30)


@pytest.mark.asyncio
async def test_fetch_candidates_keeps_earlier_pages_if_a_later_one_fails(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    monkeypatch.setattr(
        w3_audit,
        "fetch",
        AsyncMock(
            side_effect=lambda url: (
                {"data": [gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH")]}
                if url.endswith("page=1") and "trending" in url
                else {"error": True, "status": 429}
            )
        ),
    )

    out, err = await w3_audit.fetch_candidates(pages=3)

    assert err is None
    assert [c["symbol"] for c in out] == ["AAA"]


@pytest.mark.asyncio
async def test_fetch_candidates_reports_first_page_failure(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    monkeypatch.setattr(
        w3_audit, "fetch", AsyncMock(return_value={"error": True, "status": 500})
    )

    assert await w3_audit.fetch_candidates() == ([], "fetch failed (status 500)")


@pytest.mark.asyncio
async def test_fetch_candidates_stops_at_an_empty_page(monkeypatch):
    monkeypatch.setattr(w3_audit, "NETWORKS", {"Base": {"weth": WETH}})
    fetch = AsyncMock(
        side_effect=[
            {"data": [gecko_pool("0xp1", "0xaaa", WETH, "AAA / WETH")]},
            {"data": []},
            {"data": []},
        ]
    )
    monkeypatch.setattr(w3_audit, "fetch", fetch)

    await w3_audit.fetch_candidates(pages=5)

    assert fetch.await_count == 3


@pytest.mark.asyncio
async def test_fetch_candidates_reads_each_dex_and_keeps_the_deeper_pool(monkeypatch):
    monkeypatch.setattr(
        w3_audit,
        "NETWORKS",
        {"Base": {"weth": WETH, "gecko_dexes": ("uniswap-v2-base", "uniswap-v3-base")}},
    )

    def page(url):
        if not url.endswith("=1"):
            return {"data": []}
        if "uniswap-v2-base" in url:
            a, b = (
                gecko_pool("0xv2a", "0xaaa", WETH, "AAA / WETH"),
                gecko_pool("0xv2b", "0xbbb", WETH, "BBB / WETH"),
            )
            a["attributes"]["reserve_in_usd"] = "100"
            b["attributes"]["reserve_in_usd"] = "900"
        else:
            a, b = (
                gecko_pool("0xv3a", "0xaaa", WETH, "AAA / WETH 0.3%"),
                gecko_pool("0xv3b", "0xbbb", WETH, "BBB / WETH 1%"),
            )
            a["attributes"]["reserve_in_usd"] = "500"
            b["attributes"]["reserve_in_usd"] = "50"
        return {"data": [a, b]}

    monkeypatch.setattr(w3_audit, "fetch", AsyncMock(side_effect=page))

    out, err = await w3_audit.fetch_candidates()

    assert err is None
    assert [(c["symbol"], c["pair_addr"]) for c in out] == [
        ("AAA", "0xv3a"),
        ("BBB", "0xv2b"),
    ]


@pytest.mark.asyncio
async def test_the_last_hours_trending_pools_join_in_on_known_exchanges(monkeypatch):
    monkeypatch.setattr(
        w3_audit,
        "NETWORKS",
        {"Base": {"weth": WETH, "gecko_dexes": ("uniswap-v3-base",)}},
    )
    hot, slip = (
        gecko_pool("0xhot", "0xaaa", WETH, "HOT / WETH"),
        gecko_pool("0xslip", "0xbbb", WETH, "SLIP / WETH"),
    )
    hot["relationships"]["dex"] = {"data": {"id": "uniswap-v3-base"}}
    slip["relationships"]["dex"] = {"data": {"id": "aero-slipstream-base"}}
    urls = []

    async def fetch(url):
        urls.append(url)
        trending = "/trending_pools?duration=1h&page=1" in url
        return {"data": [hot, slip] if trending else []}

    monkeypatch.setattr(w3_audit, "fetch", fetch)

    out, err = await w3_audit.fetch_candidates(pages=1)

    assert err is None
    assert [c["symbol"] for c in out] == ["HOT"]
    assert any("/dexes/uniswap-v3-base/pools" in url for url in urls)


@pytest.mark.asyncio
async def test_fetch_candidates_includes_aerodrome_pools(monkeypatch):
    dexes = NETWORKS["Base"]["gecko_dexes"]
    assert "aerodrome-base" in dexes
    monkeypatch.setattr(
        w3_audit, "NETWORKS", {"Base": {"weth": WETH, "gecko_dexes": dexes}}
    )

    def page(url):
        if "aerodrome-base" in url and url.endswith("=1"):
            return {"data": [gecko_pool("0xaero", "0xaaa", WETH, "AAA / WETH")]}
        return {"data": []}

    monkeypatch.setattr(w3_audit, "fetch", AsyncMock(side_effect=page))

    out, err = await w3_audit.fetch_candidates()

    assert err is None
    assert [(c["symbol"], c["pair_addr"]) for c in out] == [("AAA", "0xaero")]


@pytest.mark.asyncio
async def test_top_holder_ignores_pools_lockers_and_burns(monkeypatch):
    token = "0x" + "ab" * 20
    holders = [
        {"address": "0x" + "01" * 20, "percent": "0.60", "is_contract": 1},
        {"address": "0x" + "02" * 20, "percent": "0.20", "is_locked": 1},
        {"address": "0x000000000000000000000000000000000000dead", "percent": "0.10"},
        {"address": "0x" + "03" * 20, "percent": "0.05", "tag": "Exchange"},
        {"address": "0x" + "04" * 20, "percent": "0.03"},
    ]
    body = {
        "result": {
            token: {"is_open_source": "1", "owner_address": "", "holders": holders}
        }
    }

    class Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def get(self, url):
            return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(w3_audit.httpx, "AsyncClient", Client)

    _, _, gp = await w3_audit.get_security_audit(token, 8453)

    assert gp["top_holder_pct"] == pytest.approx(3.0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "flags,status,trap",
    [
        ({}, "clear", False),
        ({"is_mintable": "1"}, "owner-controls", False),
        ({"is_proxy": "1", "transfer_pausable": "1"}, "owner-controls", False),
        ({"is_honeypot": "1"}, "honey-pot", True),
        ({"is_mintable": "1", "owner_change_balance": "1"}, "risky-owner", True),
        ({"hidden_owner": "1"}, "risky-owner", True),
        ({"hidden_owner": "1", "cannot_sell_all": "1"}, "honey-pot", True),
        ({"buy_tax": "0.12"}, "high-tax", False),
        ({"sell_tax": "0.10"}, "clear", False),
    ],
    ids=[
        "clean",
        "mintable",
        "upgradeable",
        "honeypot",
        "balance-control",
        "hidden-owner",
        "trap-wins",
        "buy-tax-over-10",
        "tax-at-10",
    ],
)
async def test_owner_controls_are_kept_apart_from_real_traps(
    monkeypatch, flags, status, trap
):
    token = "0x" + "ab" * 20
    body = {
        "result": {
            token: {
                "is_open_source": "1",
                "owner_address": "",
                "buy_tax": "0",
                "sell_tax": "0",
                **flags,
            }
        }
    }

    class Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def get(self, url):
            return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(w3_audit.httpx, "AsyncClient", Client)

    sec_status, _, gp = await w3_audit.get_security_audit(token, 8453)

    assert sec_status == status
    assert gp["is_honeypot"] is trap


@pytest.mark.asyncio
async def test_goplus_with_no_result_is_no_data_not_an_error(monkeypatch):
    class Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def get(self, url):
            body = {"code": 4029, "message": "too many requests", "result": None}
            return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    reported = []
    monkeypatch.setattr(w3_audit.httpx, "AsyncClient", Client)
    monkeypatch.setattr(w3_audit.sentry_sdk, "capture_exception", reported.append)

    assert await w3_audit.get_security_audit("0xtoken", 8453) == (
        "no-data",
        False,
        None,
    )
    assert reported == []


def v4_gecko_pool(address, token, quote, liq=500_000):
    return {
        "attributes": {
            "address": address,
            "name": f"{token[-4:]} / ETH",
            "reserve_in_usd": str(liq),
            "price_change_percentage": {"h1": "5"},
            "pool_created_at": "2026-12-01T00:00:00Z",
        },
        "relationships": {
            "base_token": {"data": {"id": f"base_{token}"}},
            "quote_token": {"data": {"id": f"base_{quote}"}},
        },
    }


@pytest.mark.asyncio
async def test_candidates_include_v4_pools_paired_with_native_eth(monkeypatch):
    v4_id = "0x" + "cd" * 32
    native = "0x" + "00" * 20
    usdc = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
    pages = {
        "uniswap-v4-base": [
            v4_gecko_pool(v4_id, "0x" + "aa" * 20, native),
            v4_gecko_pool("0x" + "ef" * 32, "0x" + "bb" * 20, usdc),
        ],
        "uniswap-v2-base": [v4_gecko_pool("0x" + "12" * 20, "0x" + "cc" * 20, native)],
    }

    async def fetch(url):
        dex = url.split("/dexes/")[1].split("/")[0] if "/dexes/" in url else ""
        return {"data": pages.get(dex, []) if url.endswith("page=1") else []}

    monkeypatch.setattr(w3_audit, "fetch", fetch)
    monkeypatch.setattr(w3_audit, "GECKO_PAUSE", 0)

    found, error = await w3_audit.fetch_candidates(pages=1)

    assert error is None
    assert [(c["pair_addr"], c["v4"]) for c in found] == [(v4_id, True)]


def goplus_answering(status, body):
    class Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def get(self, url):
            return httpx.Response(status, json=body, request=httpx.Request("GET", url))

    return Client


@pytest.mark.asyncio
async def test_goplus_down_is_no_data_and_only_a_warning(monkeypatch, caplog):
    reported = MagicMock()
    monkeypatch.setattr(
        w3_audit.httpx, "AsyncClient", goplus_answering(503, {"error": "down"})
    )
    monkeypatch.setattr(w3_audit.sentry_sdk, "capture_exception", reported)

    assert await w3_audit.get_security_audit("0xtoken", 8453) == (
        "no-data",
        False,
        None,
    )
    reported.assert_not_called()
    assert "[GoPlus]" in caplog.text


@pytest.mark.asyncio
async def test_a_goplus_answer_we_cant_read_still_goes_to_sentry(monkeypatch):
    reported = MagicMock()
    monkeypatch.setattr(
        w3_audit.httpx,
        "AsyncClient",
        goplus_answering(200, {"result": {"0xtoken": {"holders": [7]}}}),
    )
    monkeypatch.setattr(w3_audit.sentry_sdk, "capture_exception", reported)

    assert (await w3_audit.get_security_audit("0xtoken", 8453))[0] == "no-data"
    reported.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, sentry",
    [(TimeoutError(), False), (KeyError("weth"), True)],
    ids=["rpc-timeout", "our-bug"],
)
async def test_a_pool_read_failure_is_a_warning_unless_it_is_our_bug(
    monkeypatch, caplog, error, sentry
):
    reported = MagicMock()
    monkeypatch.setattr(w3_audit, "open_w3", AsyncMock(side_effect=error))
    monkeypatch.setattr(w3_audit.sentry_sdk, "capture_exception", reported)

    stats = await w3_audit.get_token_metrics(
        {"target_address": "0x" + "11" * 20, "pair_address": "0x" + "22" * 20},
        NETWORKS["Base"],
    )

    assert stats["success"] is False
    assert reported.called is sentry
    assert ("[RPC]" in caplog.text) is not sentry
