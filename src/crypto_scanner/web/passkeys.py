"""Fingerprint login, when the scanner has its own login: each device can keep
a passkey, so the owner logs in with a fingerprint or face instead of the
password."""

import json
import os
import time
from datetime import date

import sentry_sdk
import webauthn
from aiohttp import web
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from ..db.access import access_save
from ..settings import ACCESS
from . import auth, devices
from .core import DEVICE, HOME

CHALLENGES: dict[str, float] = {}


def site(request: web.Request) -> tuple[str, str]:
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    return request.host.split(":")[0], f"{proto}://{request.host}"


def challenge() -> bytes:
    made = os.urandom(32)
    now = time.time()
    for old in [c for c, t in CHALLENGES.items() if t < now]:
        CHALLENGES.pop(old)
    CHALLENGES[bytes_to_base64url(made)] = now + 300
    return made


def challenge_used(sent: dict) -> bytes | None:
    try:
        client = json.loads(
            base64url_to_bytes(sent["response"]["clientDataJSON"]).decode()
        )
        if CHALLENGES.pop(client["challenge"], 0) > time.time():
            return base64url_to_bytes(client["challenge"])
    except Exception:
        return None
    return None


async def login_options(request: web.Request) -> web.Response:
    rp_id, _ = site(request)
    return web.Response(
        text=webauthn.options_to_json(
            webauthn.generate_authentication_options(
                rp_id=rp_id,
                challenge=challenge(),
                allow_credentials=[
                    PublicKeyCredentialDescriptor(id=base64url_to_bytes(k["id"]))
                    for k in ACCESS["passkeys"]
                ],
                user_verification=UserVerificationRequirement.REQUIRED,
            )
        ),
        content_type="application/json",
    )


async def login(request: web.Request) -> web.Response:
    """Log in with a passkey this site made earlier."""
    if auth.locked():
        raise web.HTTPForbidden()
    credential = (await request.json()).get("credential") or {}
    rp_id, origin = site(request)
    expected = challenge_used(credential)
    stored = next(
        (k for k in ACCESS["passkeys"] if k["id"] == credential.get("id")), None
    )
    try:
        if not expected or stored is None:
            raise ValueError("unknown passkey or challenge")
        checked = webauthn.verify_authentication_response(
            credential=credential,
            expected_challenge=expected,
            expected_rp_id=rp_id,
            expected_origin=origin,
            credential_public_key=base64url_to_bytes(stored["key"]),
            credential_current_sign_count=stored.get("count", 0),
            require_user_verification=True,
        )
    except Exception:
        auth.FAILS.append(time.time())
        raise web.HTTPForbidden() from None
    auth.FAILS.clear()
    await access_save(
        "passkeys",
        [
            {**k, "count": checked.new_sign_count} if k is stored else k
            for k in ACCESS["passkeys"]
        ],
    )
    response = web.json_response({"to": request.app[HOME]})
    await devices.start(request, response, stored.get("device", ""))
    return response


async def register_options(request: web.Request) -> web.Response:
    rp_id, _ = site(request)
    return web.Response(
        text=webauthn.options_to_json(
            webauthn.generate_registration_options(
                rp_id=rp_id,
                rp_name="Crypto Scanner",
                user_name="Crypto Scanner",
                user_id=b"owner",
                challenge=challenge(),
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.PREFERRED,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
                exclude_credentials=[
                    PublicKeyCredentialDescriptor(id=base64url_to_bytes(k["id"]))
                    for k in ACCESS["passkeys"]
                ],
            )
        ),
        content_type="application/json",
    )


async def register(request: web.Request) -> web.Response:
    """Keep the passkey this device just made, tied to this device."""
    rp_id, origin = site(request)
    try:
        credential = json.loads(str((await request.post()).get("credential", "")))
        expected = challenge_used(credential)
        if not expected:
            raise ValueError("unknown challenge")
        made = webauthn.verify_registration_response(
            credential=credential,
            expected_challenge=expected,
            expected_rp_id=rp_id,
            expected_origin=origin,
            require_user_verification=True,
        )
    except Exception as e:
        sentry_sdk.capture_exception(e)
        raise web.HTTPBadRequest(text="Fingerprint login didn't turn on.") from None
    device = (request.get(DEVICE) or {}).get("id", "")
    await access_save(
        "passkeys",
        [
            *(k for k in ACCESS["passkeys"] if k.get("device") != device),
            {
                "device": device,
                "id": bytes_to_base64url(made.credential_id),
                "key": bytes_to_base64url(made.credential_public_key),
                "count": made.sign_count,
                "added": date.today().isoformat(),
            },
        ],
    )
    return web.json_response({"ok": True})


async def remove(request: web.Request) -> web.Response:
    """Turn fingerprint login off on this device."""
    device = (request.get(DEVICE) or {}).get("id", "")
    await access_save(
        "passkeys", [k for k in ACCESS["passkeys"] if k.get("device") != device]
    )
    return web.json_response({"ok": True})
