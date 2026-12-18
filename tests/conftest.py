from datetime import datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from aiohttp import ClientSession, TCPConnector
from web3 import AsyncHTTPProvider, AsyncWeb3, Web3

import crypto_scanner.w3 as w3_service
from crypto_scanner import jobs
from crypto_scanner.networks import NETWORKS
from crypto_scanner.settings import ACCESS, OPTION_DEFAULTS, OPTIONS, SETTINGS


def utc(year, month, day, hour=12):
    return datetime(year, month, day, hour, tzinfo=ZoneInfo("UTC"))


def freeze_datetime(monkeypatch, fixed_utc, module):
    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_utc.astimezone(tz) if tz else fixed_utc

    monkeypatch.setattr(module, "datetime", FakeDatetime)


class FakeCursor:
    def __init__(
        self, *, fetchone=None, fetchall=None, rowcount=1, lastrowid=7, error=None
    ):
        self.fetchone_values = list(fetchone or [])
        self.fetchall_values = list(fetchall or [])
        self.rowcount = rowcount
        self.lastrowid = lastrowid
        self.error = error
        self.calls = []
        self._fetchone_index = 0
        self._fetchall_index = 0
        self.execute = AsyncMock(side_effect=self._execute)
        self.fetchone = AsyncMock(side_effect=self._fetchone)
        self.fetchall = AsyncMock(side_effect=self._fetchall)

    async def _execute(self, *args):
        self.calls.append(args)
        if self.error:
            raise self.error

    async def _fetchone(self):
        if self._fetchone_index >= len(self.fetchone_values):
            return None
        value = self.fetchone_values[self._fetchone_index]
        self._fetchone_index += 1
        if isinstance(value, Exception):
            raise value
        return value

    async def _fetchall(self):
        if self._fetchall_index >= len(self.fetchall_values):
            return []
        value = self.fetchall_values[self._fetchall_index]
        self._fetchall_index += 1
        if isinstance(value, Exception):
            raise value
        return value


class FakeSession:
    def __init__(self, cursor):
        self.cursor = cursor

    async def __aenter__(self):
        return self.cursor

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def __call__(self):
        return self


@pytest.fixture
def make_cursor():
    return FakeCursor


@pytest.fixture
def patch_session(monkeypatch):
    def _patch(module, cursor):
        session = FakeSession(cursor)
        monkeypatch.setattr(module, "db_session", session)
        return cursor

    return _patch


TEST_KEY = "0x" + "11" * 32
SAMPLE_ADDR = "0x4200000000000000000000000000000000000006"
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
WETH = "0x4200000000000000000000000000000000000006"
AERO_FACTORY = NETWORKS["Base"]["aero_factory"]


async def try_urls(urls, coro_fn):
    last_err = None
    for url in urls:
        w3 = AsyncWeb3(AsyncHTTPProvider(url, request_kwargs={"timeout": 20}))
        await w3.provider.cache_async_session(ClientSession(connector=TCPConnector()))
        try:
            return await coro_fn(w3)
        except Exception as e:
            last_err = e
        finally:
            await w3.provider.disconnect()
    raise last_err or RuntimeError("no urls")


def base_urls():
    conf = NETWORKS["Base"]
    return conf, [conf["rpc"]["url"]] + [
        f["url"] for f in conf.get("rpc_fallbacks", [])
    ]


def contract_at(abi):
    w3 = AsyncWeb3(AsyncHTTPProvider("https://example.invalid"))
    return w3.eth.contract(address=Web3.to_checksum_address(SAMPLE_ADDR), abi=abi)


def addr_word(addr):
    return "00" * 12 + addr[2:]


@pytest.fixture(autouse=True)
def scanner_settings(monkeypatch):
    for name, value in {
        "password_hash": None,
        "secret_key": "test-secret",
        "signed_in": None,
        "login_url": None,
        "home_url": None,
        "home_name": None,
        "notify": None,
        "db_url": None,
        "wallet_address": "0x" + "22" * 20,
        "private_key": TEST_KEY,
        "timezone": "Europe/London",
        "test_mode": False,
        "mode": None,
        "env_prefix": "",
    }.items():
        monkeypatch.setattr(SETTINGS, name, value)
    OPTIONS.clear()
    OPTIONS.update(OPTION_DEFAULTS, trending_mode=2)
    ACCESS.update(devices=[], passkeys=[])
    jobs.REPORTED.clear()
    jobs.LAST_HEALTH.clear()
    yield SETTINGS
    OPTIONS.clear()
    OPTIONS.update(OPTION_DEFAULTS)


@pytest.fixture(autouse=True)
async def _close_w3():
    yield
    await w3_service.close_w3()
