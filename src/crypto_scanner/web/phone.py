"""The phone side when the scanner runs on its own: the service worker that
shows notifications, the app manifest, and saving which devices allowed
notifications."""

import json

from aiohttp import web

from ..db.access import access_save
from ..settings import ACCESS
from .core import DEVICE, HOME
from .pages import PATHS

SERVICE_WORKER = (
    "self.addEventListener('install',()=>self.skipWaiting());"
    "self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));"
    "self.addEventListener('push',e=>{const d=e.data?e.data.json():{};"
    "e.waitUntil(self.registration.showNotification(d.title||'Crypto Scanner',"
    "{body:d.body||'',tag:d.tag,data:{url:d.url}}))});"
    "self.addEventListener('notificationclick',e=>{e.notification.close();"
    "const u=(e.notification.data||{}).url||self.registration.scope;"
    "e.waitUntil(clients.matchAll({type:'window'}).then(ws=>{"
    "const w=ws.find(w=>'navigate' in w);"
    "return w?w.navigate(u).then(c=>c&&c.focus()):clients.openWindow(u)}))});"
)


async def service_worker(request: web.Request) -> web.Response:
    return web.Response(
        text=SERVICE_WORKER,
        content_type="text/javascript",
        headers={"Cache-Control": "no-cache"},
    )


async def manifest(request: web.Request) -> web.Response:
    home = request.app[HOME]
    return web.json_response(
        {
            "name": "Crypto Scanner",
            "short_name": "Scanner",
            "start_url": home,
            "scope": home,
            "display": "standalone",
            "background_color": "#0f1216",
            "theme_color": "#0f1216",
            "icons": [
                {"src": f"{home}icon.svg", "sizes": "any", "type": "image/svg+xml"}
            ],
        },
        content_type="application/manifest+json",
    )


async def app_icon(request: web.Request) -> web.Response:
    return web.Response(
        text="<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>"
        "<rect width='24' height='24' rx='5' fill='#1f6feb'/>"
        "<g transform='translate(4 4) scale(.667)' fill='none' stroke='#fff' "
        "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>"
        f"<path d='{PATHS['logo']}'/></g></svg>",
        content_type="image/svg+xml",
    )


async def push_save(request: web.Request) -> web.Response:
    """Remember this device for notifications, or forget it (off)."""
    sent = await request.post()
    device = (request.get(DEVICE) or {}).get("id", "")
    kept = [p for p in ACCESS["phones"] if p.get("device") != device]
    if sent.get("off"):
        await access_save("phones", kept)
        return web.json_response({"ok": True})
    try:
        phone = json.loads(str(sent.get("phone", "")))
        endpoint, keys = str(phone["endpoint"]), phone["keys"]
        if not endpoint.startswith("https://"):
            raise ValueError("not a push address")
        saved = {"p256dh": str(keys["p256dh"]), "auth": str(keys["auth"])}
    except (ValueError, KeyError, TypeError):
        raise web.HTTPBadRequest(text="That isn't a device to send to.") from None
    await access_save(
        "phones",
        [
            *(p for p in kept if p.get("endpoint") != endpoint),
            {"endpoint": endpoint, "keys": saved, "device": device},
        ],
    )
    return web.json_response({"ok": True})
