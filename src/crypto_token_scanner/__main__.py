"""Run the scanner on its own with `python -m crypto_token_scanner`."""

import asyncio
import os

import sentry_sdk
from aiohttp import web
from dotenv import find_dotenv, load_dotenv

from crypto_token_scanner import add_web_routes, start_scanner_bot, stop_scanner_bot


async def main() -> None:
    load_dotenv(find_dotenv(usecwd=True))
    sentry_sdk.init(dsn=os.environ.get("SENTRY_DSN"))
    try:
        await start_scanner_bot()
    except ValueError as e:
        print(f"❌ {e}. Add them to .env (see .env.example).")
        return
    runner = None
    if os.environ.get("PORT"):
        app = web.Application()
        add_web_routes(app)

        async def to_site(request: web.Request) -> web.Response:
            raise web.HTTPFound("/scanner/")

        app.router.add_get("/", to_site)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", int(os.environ["PORT"])).start()
        print(f"🌐 Website running on port {os.environ['PORT']}")
    try:
        await asyncio.Event().wait()
    finally:
        if runner is not None:
            await runner.cleanup()
        await stop_scanner_bot()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
