from datetime import datetime

import pytest

from crypto_scanner.db import alerts
from crypto_scanner.settings import ACCESS


@pytest.fixture
def saved(monkeypatch):
    rows = []

    async def save(name, value):
        rows.append((name, value))
        ACCESS[name] = value

    monkeypatch.setattr(alerts, "access_save", save)
    monkeypatch.setitem(ACCESS, "alerts", [])
    monkeypatch.setattr(alerts, "KEEP", 2)
    return rows


@pytest.mark.asyncio
async def test_alerts_are_kept_newest_first_up_to_the_limit(saved):
    await alerts.alert_add("one")
    await alerts.alert_add("two", [("Tx", "https://basescan.org")])
    await alerts.alert_add("three")

    got = alerts.alerts_get()
    assert [a["text"] for a in got] == ["three", "two"]
    assert [a["id"] for a in got] == [3, 2]
    assert got[1]["links"] == [["Tx", "https://basescan.org"]]
    assert isinstance(got[0]["sent_at"], datetime) and got[0]["sent_at"].tzinfo
    assert {name for name, _ in saved} == {"alerts"}


@pytest.mark.asyncio
async def test_clearing_one_alert_or_all(saved):
    await alerts.alert_add("one")
    await alerts.alert_add("two")

    await alerts.alerts_clear(1)
    assert [a["text"] for a in ACCESS["alerts"]] == ["two"]

    await alerts.alerts_clear()
    assert ACCESS["alerts"] == []


def test_the_tile_note_counts_waiting_alerts(monkeypatch):
    from crypto_scanner import crypto_tile

    monkeypatch.setitem(ACCESS, "alerts", [])
    assert crypto_tile()["note"] == ""
    monkeypatch.setitem(ACCESS, "alerts", [{"id": 1}])
    assert crypto_tile()["note"] == "1 alert"
    monkeypatch.setitem(ACCESS, "alerts", [{"id": 1}, {"id": 2}])
    assert crypto_tile("/x")["note"] == "2 alerts"
