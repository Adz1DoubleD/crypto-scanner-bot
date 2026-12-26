"""Web3 connections with RPC fallback, and pool type detection."""

import asyncio
import logging
import time
from typing import Any

import sentry_sdk
from aiohttp import ClientError, ClientResponse, ClientSession, TCPConnector
from web3 import AsyncHTTPProvider, AsyncWeb3, Web3
from web3.exceptions import (
    BadFunctionCallOutput,
    BadResponseFormat,
    ContractLogicError,
    ProviderConnectionError,
    TooManyRequests,
    Web3RPCError,
)

from ..networks import AERO_POOL_ABI, NETWORKS, V3_POOL_ABI
from .slipstream import SLIP_POOL_ABI

logger = logging.getLogger(__name__)
RPC_ERRORS = (
    ClientError,
    TimeoutError,
    ConnectionError,
    ProviderConnectionError,
    TooManyRequests,
    Web3RPCError,
    BadResponseFormat,
)

w3_cache: dict[str, AsyncWeb3] = {}
rpc_failed: dict[str, float] = {}
rpc_working: dict[str, tuple[str, float]] = {}
RPC_RETRY_AFTER = 300
RPC_LIMIT_WAIT = 24 * 3600
RPC_LIMIT_WORDS = ("monthly", "daily", "quota", "capacity", "credits")

pool_fees: dict[str, int | None] = {}
aero_pools: dict[str, bool | None] = {}
slip_pools: dict[str, dict[str, Any] | None] = {}
POOL_CACHE_SIZE = 2000


async def get_w3_service(config: dict[str, Any]) -> tuple[list[str], list[str]]:
    rpcs = [config["rpc"]] + config.get("rpc_fallbacks", [])

    async def probe(rpc: dict[str, Any]) -> tuple[str, bool]:
        provider = AsyncHTTPProvider(rpc["url"], request_kwargs={"timeout": 5})
        await provider.cache_async_session(
            ClientSession(
                raise_for_status=True, connector=TCPConnector(force_close=True)
            )
        )
        w3 = AsyncWeb3(provider)
        try:
            start = time.perf_counter()
            if await w3.is_connected():
                await w3.eth.block_number
                latency = int((time.perf_counter() - start) * 1000)
                return f"{rpc['name']} 🟢 {latency}ms", True
            return f"{rpc['name']} ❌ Offline", False
        except Exception as e:
            err = str(e).lower()
            if "429" in err or "rate limit" in err:
                reason = "Rate Limited"
            elif "timeout" in err:
                reason = "Timeout"
            elif "connection" in err:
                reason = "Connection Error"
            else:
                reason = "Offline"
            return f"{rpc['name']} ❌ {reason}", False
        finally:
            await provider.disconnect()

    checks = await asyncio.gather(*(probe(r) for r in rpcs))
    lines = [line for line, _ in checks]
    down = [line for line, ok in checks if not ok]
    return lines, down


async def close_w3() -> None:
    for w3 in w3_cache.values():
        await w3.provider.disconnect()
    w3_cache.clear()
    rpc_failed.clear()
    rpc_working.clear()


async def open_w3(conf: dict) -> AsyncWeb3:
    network_name = next((k for k, v in NETWORKS.items() if v is conf), "")
    now = time.time()

    if network_name in rpc_working:
        url, ts = rpc_working[network_name]
        if now >= rpc_failed.get(url, 0) and now - ts < 300 and url in w3_cache:
            return w3_cache[url]

    rpcs = [conf["rpc"]] + conf.get("rpc_fallbacks", [])

    for rpc in rpcs:
        url = rpc["url"]
        name = rpc["name"]

        if time.time() < rpc_failed.get(url, 0):
            continue

        if url not in w3_cache:

            async def check(response: ClientResponse, url: str = url) -> None:
                if response.status in (402, 429):
                    body = (await response.text()).lower()
                    wait = (
                        RPC_LIMIT_WAIT
                        if response.status == 402
                        or any(word in body for word in RPC_LIMIT_WORDS)
                        else RPC_RETRY_AFTER
                    )
                    rpc_failed[url] = time.time() + wait
                response.raise_for_status()

            provider = AsyncHTTPProvider(url, request_kwargs={"timeout": 10})
            await provider.cache_async_session(
                ClientSession(
                    raise_for_status=check, connector=TCPConnector(force_close=True)
                )
            )
            w3_cache[url] = AsyncWeb3(provider)
        try:
            await w3_cache[url].eth.block_number
            rpc_working[network_name] = (url, time.time())
            return w3_cache[url]
        except Exception as e:
            if not isinstance(e, RPC_ERRORS):
                sentry_sdk.capture_exception(e)
            if rpc_failed.get(url, 0) - time.time() > RPC_RETRY_AFTER:
                logger.warning(
                    "[RPC] %s (%s) hit its usage limit, skipping it for %sh",
                    name,
                    network_name,
                    RPC_LIMIT_WAIT // 3600,
                )
            else:
                logger.warning(
                    "[RPC] %s (%s) failed (%s), trying it again in %s min",
                    name,
                    network_name,
                    type(e).__name__,
                    RPC_RETRY_AFTER // 60,
                )
                rpc_failed[url] = time.time() + RPC_RETRY_AFTER
            continue

    raise ConnectionError("❌ All RPC endpoints failed")


async def pool_kind(
    w3: AsyncWeb3, conf: dict[str, Any], pair_addr: str | None
) -> tuple[bool | None, int | None, dict[str, Any] | None]:
    """An Aerodrome classic pool's stable flag, a Uniswap v3 pool's fee, or a
    Slipstream pool's router, quoter and tick spacing; all None for Uniswap v2."""
    stable = await _aero_stable(w3, conf, pair_addr)
    slip = await _slipstream(w3, conf, pair_addr) if stable is None else None
    fee = (
        await _pool_fee(w3, pair_addr)
        if pair_addr and stable is None and slip is None
        else None
    )
    return stable, fee, slip


async def _slipstream(
    w3: AsyncWeb3, conf: dict[str, Any], pair_addr: str | None
) -> dict[str, Any] | None:
    factories = conf.get("slipstream") or {}
    if not factories or not pair_addr:
        return None
    key = pair_addr.lower()
    if key not in slip_pools:
        if len(slip_pools) >= POOL_CACHE_SIZE:
            slip_pools.clear()
        address = Web3.to_checksum_address(pair_addr)
        pool = w3.eth.contract(address=address, abi=SLIP_POOL_ABI)
        try:
            found = factories.get((await pool.functions.factory().call()).lower())
            slip_pools[key] = found and {
                **found,
                "pool": address,
                "tick_spacing": await pool.functions.tickSpacing().call(),
            }
        except (BadFunctionCallOutput, ContractLogicError):
            slip_pools[key] = None
    return slip_pools[key]


async def _aero_stable(
    w3: AsyncWeb3, conf: dict[str, Any], pair_addr: str | None
) -> bool | None:
    factory = conf.get("aero_factory")
    if not factory or not pair_addr:
        return None
    key = pair_addr.lower()
    if key not in aero_pools:
        if len(aero_pools) >= POOL_CACHE_SIZE:
            aero_pools.clear()
        pool = w3.eth.contract(
            address=Web3.to_checksum_address(pair_addr), abi=AERO_POOL_ABI
        )
        try:
            if (await pool.functions.factory().call()).lower() == factory.lower():
                aero_pools[key] = await pool.functions.stable().call()
            else:
                aero_pools[key] = None
        except (BadFunctionCallOutput, ContractLogicError):
            aero_pools[key] = None
    return aero_pools[key]


async def _pool_fee(w3: AsyncWeb3, pair_addr: str) -> int | None:
    key = pair_addr.lower()
    if key not in pool_fees:
        if len(pool_fees) >= POOL_CACHE_SIZE:
            pool_fees.clear()
        pool = w3.eth.contract(
            address=Web3.to_checksum_address(pair_addr), abi=V3_POOL_ABI
        )
        try:
            pool_fees[key] = await pool.functions.fee().call()
        except (BadFunctionCallOutput, ContractLogicError):
            pool_fees[key] = None
    return pool_fees[key]
