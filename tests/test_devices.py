from datetime import datetime
from zoneinfo import ZoneInfo

from crypto_scanner.devices import device_name
from crypto_scanner.settings import ACCESS, SETTINGS
from test_website import client, form_token, signed_in, site  # noqa: F401

TODAY = datetime.now(ZoneInfo(SETTINGS.timezone)).date().isoformat()


async def test_logging_in_adds_this_device(client):  # noqa: F811
    headers = await signed_in(client)
    text = await (await client.get("/scanner/settings", headers=headers)).text()

    [device] = ACCESS["devices"]
    assert device["used"] == TODAY and device["session"]
    assert "This device · Used today" in text
    assert "data-ask='Rename Device' data-field='Name'" in text
    assert "id='finger-row'" in text and "All other devices" not in text


async def test_another_device_can_be_logged_out_with_its_fingerprint(client):  # noqa: F811
    headers = await signed_in(client)
    ACCESS["devices"].append({"id": "old", "name": "Mac · Safari", "used": TODAY})
    ACCESS["passkeys"] = [{"id": "k", "device": "old", "key": "x"}]
    page = await (await client.get("/scanner/settings", headers=headers)).text()
    token = await form_token(client, headers)

    await client.post(
        "/scanner/devices/old/remove", data={"csrf": token}, headers=headers
    )

    assert "data-confirm='Log out Mac · Safari?' data-yes='Log Out' " in page
    assert "Log Out All" in page
    assert [d["name"] for d in ACCESS["devices"]] != ["Mac · Safari"]
    assert len(ACCESS["devices"]) == 1 and ACCESS["passkeys"] == []


async def test_a_device_is_renamed_and_logging_out_ends_only_its_session(client):  # noqa: F811
    headers = await signed_in(client)
    token = await form_token(client, headers)
    this = ACCESS["devices"][0]["id"]

    await client.post(
        f"/scanner/devices/{this}/rename",
        data={"csrf": token, "name": "  My PC  "},
        headers=headers,
    )
    await client.post("/scanner/logout", data={"csrf": token}, headers=headers)
    after = await client.get("/scanner/", headers=headers)

    assert ACCESS["devices"][0]["name"] == "My PC"
    assert "session" not in ACCESS["devices"][0]
    assert "Log In</button>" in await after.text()


async def test_the_login_page_offers_fingerprint_once_one_is_set_up(client):  # noqa: F811
    before = await (await client.get("/scanner/login")).text()
    ACCESS["passkeys"] = [{"id": "k", "device": "d", "key": "x"}]
    after = await (await client.get("/scanner/login")).text()
    bad = await client.post("/scanner/passkey/login", json={"credential": {"id": "k"}})

    assert "Log In with Fingerprint" not in before
    assert "Log In with Fingerprint" in after and "or use your password" in after
    assert bad.status == 403


async def test_inside_a_host_my_devices_links_to_the_hosts(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(SETTINGS, "signed_in", lambda request: True)
    monkeypatch.setattr(SETTINGS, "home_name", "yarco")
    monkeypatch.setattr(SETTINGS, "devices_url", "/settings")

    text = await (await client.get("/scanner/settings")).text()

    assert "Managed in yarco" in text and "href='/settings'>Open</a>" in text
    assert "finger-row" not in text and "Rename Device" not in text


def test_device_names_come_from_the_browser():
    assert device_name("Mozilla (iPhone) Safari") == "iPhone · Safari"
    assert device_name("") == "Device"


async def test_set_up_this_device_is_offered_only_on_its_own_without_a_key(
    client,  # noqa: F811
    monkeypatch,
):
    headers = await signed_in(client)
    first = await (await client.get("/scanner/", headers=headers)).text()
    ACCESS["passkeys"] = [{"id": "k", "device": ACCESS["devices"][0]["id"]}]
    with_key = await (await client.get("/scanner/", headers=headers)).text()
    monkeypatch.setattr(SETTINGS, "signed_in", lambda request: True)
    hosted = await (await client.get("/scanner/")).text()

    assert "Set Up This Device" in first and "scanner-setup-asked" in first
    assert "data-finger='1'" in with_key and "data-finger=''" in first
    assert "Set Up This Device" not in hosted


async def test_notifications_are_offered_when_a_push_key_is_set(  # noqa: F811
    client,  # noqa: F811
    monkeypatch,
):
    from crypto_scanner.push import new_key

    headers = await signed_in(client)
    without = await (await client.get("/scanner/settings", headers=headers)).text()
    monkeypatch.setattr(SETTINGS, "push_key", new_key())
    page = await (await client.get("/scanner/settings", headers=headers)).text()
    token = await form_token(client, headers)
    phone = {"endpoint": "https://push.example/1", "keys": {"p256dh": "k", "auth": "a"}}
    import json

    saved = await client.post(
        "/scanner/push",
        data={"csrf": token, "phone": json.dumps(phone)},
        headers=headers,
    )
    on = await (await client.get("/scanner/settings", headers=headers)).text()
    await client.post(
        "/scanner/push", data={"csrf": token, "off": "1"}, headers=headers
    )

    assert "id='push-row'" not in without and "data-key=''" in without
    assert "id='push-row'" in page and "data-key='B" in page
    assert saved.status == 200 and "data-push='1'" in on
    assert "Notifications</span><span class='muted'>On</span>" in on
    assert ACCESS["phones"] == []


async def test_the_app_files_open_without_logging_in(client):  # noqa: F811
    worker = await client.get("/scanner/sw.js")
    manifest = await (await client.get("/scanner/manifest.webmanifest")).json()

    assert worker.status == 200 and "showNotification" in await worker.text()
    assert manifest["start_url"] == "/scanner/" and manifest["display"] == "standalone"


def test_install_button_only_without_a_host():
    from crypto_scanner.pages import page

    alone = page("Overview", "", "/scanner/", token="t")
    hosted = page("Overview", "", "/scanner/", token="t", own_login=False)

    assert "id='install'" in alone and "sw.js" in alone
    assert "id='install'" not in hosted and "manifest" not in hosted


async def test_alerts_are_pushed_only_without_a_host(monkeypatch):
    from unittest.mock import AsyncMock

    import crypto_scanner.jobs as jobs

    monkeypatch.setattr(jobs, "alert_add", AsyncMock())
    sent = AsyncMock()
    monkeypatch.setattr(jobs.push, "send", sent)

    await jobs.send_alert("💰 *Sold*\n └ $A")
    monkeypatch.setattr(SETTINGS, "notify", AsyncMock())
    await jobs.send_alert("💰 *Sold*\n └ $B")

    sent.assert_awaited_once_with("Sold\n- $A")


async def test_a_busy_push_service_is_a_warning_and_a_refusal_goes_to_sentry(
    monkeypatch, caplog
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    from pywebpush import WebPushException

    import crypto_scanner.push as push

    answers = {
        "https://push.example/busy": 503,
        "https://push.example/refused": 403,
        "https://push.example/gone": 410,
    }

    async def webpush_async(info, *args, **kwargs):
        response = SimpleNamespace(status=answers[info["endpoint"]])
        raise WebPushException("push failed", response=response)

    reported = MagicMock()
    saved = AsyncMock()
    monkeypatch.setattr(push, "webpush_async", webpush_async)
    monkeypatch.setattr(push.sentry_sdk, "capture_exception", reported)
    monkeypatch.setattr(push, "access_save", saved)
    monkeypatch.setattr(SETTINGS, "push_key", "key")
    monkeypatch.setitem(
        ACCESS, "phones", [{"endpoint": url, "keys": {}} for url in answers]
    )

    await push.send("Title\nBody")

    reported.assert_called_once()
    assert reported.call_args.args[0].response.status == 403
    assert "[Push] service busy (503)" in caplog.text
    assert [p["endpoint"] for p in saved.call_args.args[1]] == [
        "https://push.example/busy",
        "https://push.example/refused",
    ]
