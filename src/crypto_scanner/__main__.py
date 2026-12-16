"""Run the scanner on its own with `python -m crypto_scanner`, or make the
PASSWORD_HASH setting with `python -m crypto_scanner password` and the PUSH_KEY
setting with `python -m crypto_scanner push-key`."""

import asyncio
import getpass
import os
import sys

import sentry_sdk
from aiohttp import web
from dotenv import find_dotenv, load_dotenv
from sentry_sdk.integrations.asyncio import AsyncioIntegration

from crypto_scanner import __version__, add_web_routes, start_scanner, stop_scanner
from crypto_scanner.auth import hash_password
from crypto_scanner.push import new_key


async def main() -> None:
    load_dotenv(find_dotenv(usecwd=True))
    sentry_sdk.init(
        dsn=os.environ.get("SENTRY_DSN"),
        release=f"crypto-scanner-bot@{__version__}",
        integrations=[AsyncioIntegration()],
    )
    try:
        await start_scanner()
    except ValueError as e:
        print(f"❌ {e}. Add them to .env (see .env.example).")
        return
    app = web.Application()
    add_web_routes(app)

    async def to_site(request: web.Request) -> web.Response:
        raise web.HTTPFound("/scanner/")

    app.router.add_get("/", to_site)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT") or 8080)
    await web.TCPSite(runner, "0.0.0.0", port).start()
    print(f"🌐 Website running on port {port}")
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await stop_scanner()


if __name__ == "__main__":
    if sys.argv[1:] == ["push-key"]:
        print(f"PUSH_KEY={new_key()}")
    elif sys.argv[1:] == ["password"]:
        first = getpass.getpass("New password: ")
        if len(first) < 10 or first != getpass.getpass("Again: "):
            sys.exit("Use at least 10 characters, the same both times.")
        print(f"PASSWORD_HASH={hash_password(first)}")
    else:
        try:
            asyncio.run(main())
        except KeyboardInterrupt:
            pass
