# Contributing

Thanks for helping. To get a copy running, follow [Run it on its own](README.md#run-it-on-its-own) in the README. Keep both monitors on 👀 Watch while you test: nothing is bought, and Watch picks are followed as if bought, so you can see what would have happened.

## Making a change

1. Create a branch from `main`.
2. Make your change, with tests for anything that changes behaviour.
3. Run the checks before pushing:
   ```bash
   pre-commit run --all-files
   mypy src
   pytest
   ```
   `pre-commit` runs Ruff and the file-size check; mypy checks the types.
4. Start each commit message with a type, which decides the next version:
   - `fix: ...` for a bug fix (1.0.0 → 1.0.1)
   - `feat: ...` for something new (1.0.0 → 1.1.0)
   - `feat!: ...` or `fix!: ...` for a change hosts must act on (1.0.0 → 2.0.0)
   - `docs:`, `test:`, `ci:`, `chore:` or `refactor:` for anything that doesn't need a release
5. Open a pull request saying what changed and why. CI runs the same checks on Python 3.12, 3.13 and 3.14, and they must pass before merging.

Tests mock the database and the chain, so they need no `.env`, network, wallet or MySQL.

## Where things go

The package lives in `src/crypto_scanner/`, and the tests run against the installed copy, so install it with `pip install -e ".[dev]"` first.

- `__init__.py`: the public API (`__all__`) and starting the scanner.
- `jobs.py`: the monitors' timers, and sending alerts (kept for Recent Alerts on the Health page and passed to a host's `notify`, or pushed to phones).
- The website, beside them: `website.py` adds its routes, `views.py` shows things, `controls.py` changes them (monitor modes, settings, buying, selling, removing, clearing, exporting), `status.py` is Health with its alerts and the Overview's balances, `auth.py` the login, `devices.py`, `passkeys.py` and `phone.py` My Devices, fingerprint and notifications, `pages.py` the layout and the ask-first popup, `core.py` what they share.
- `trading/`: the Trending Token Monitor and the sell monitor.
- `w3/`: everything that talks to the chain: candidates and checks (`audit.py`), quotes, buys and sells (`trade.py`, and `v4trade.py` for Uniswap V4 through the Universal Router).
- `networks.py`: each network's RPCs, every contract address (routers, quoters, factories, and for Uniswap V4 the PoolManager, StateView, Universal Router and Permit2), the ABIs, and the V4 router's command and action codes. A new exchange or address goes here and nowhere else.
- `db/`: the database.

## Adding a page or button

1. **The route** goes in `add_web_routes` in `website.py`: GET for pages, POST for anything that changes something.
2. **Forms** use `form()` from `core.py`, which adds the anti-forgery token every POST needs.
3. **Anything that spends, sells or deletes** asks first with `ask_button()` from `core.py`, which opens the popup; only deleting is red. Buying and selling also respect the monitor's mode.
4. **Buttons** are in Title Case (**Sell All**, **Go Live**); questions and messages are sentences.
5. **Tests**: test the page or action through the test client with made-up data.

## Rules for this repo

- **No keys, wallets or data in the repo.** CI rejects `.env`, key, keystore and data files.
- **Money moves only through `w3/trade.py`**, and only when the monitor's mode allows it. A new way to buy or sell checks `current_mode()` first.
- **Errors go to Sentry**, never to the alerts. Only catch an exception where there is a real fallback, and report it there with `sentry_sdk.capture_exception`.
- **Settings come from `settings.py`.** A new start-up setting gets a default in `SETTINGS`, an environment variable in `ENV_VARS`, a row in the README table and a line in `.env.example`. A new website setting gets a default in `OPTION_DEFAULTS`, a group in `GROUPS` and a label and limits in `LABELS` and `LIMITS`, all in `settings.py`.

## Code style

- Ruff handles linting and formatting (`pre-commit` runs it, installing its own copy, so it works without the virtual environment active). mypy checks types in CI; run `mypy src` before pushing.
- Every function has type hints. Every file starts with a one-line docstring saying what it's for, and the public functions in `__all__` have a short docstring. Other code has no comments; explain the why in the pull request.
- A leading `_` marks a function used only inside its own file. Public functions come first, then the `_` helpers.
- Keep logic inline where it is used rather than adding small helper functions.
- Files stay under 600 lines (`pre-commit` checks this).

## Releases

Releases are prepared by [release-please](https://github.com/googleapis/release-please):

1. Every merge to `main` updates a "chore(main): release X.Y.Z" pull request. It works out the next version from the commit types since the last release, bumps `version` in `pyproject.toml` and writes `CHANGELOG.md`.
2. When it's time to release, the maintainer merges that pull request once CI passes. release-please opens it as the repo's release GitHub App (`RELEASE_APP_CLIENT_ID` and `RELEASE_APP_PRIVATE_KEY` secrets), so CI runs on it like any other pull request.
3. The merge tags `vX.Y.Z` and creates the GitHub release. The tag then runs the tests, builds, and waits for the maintainer to approve the `pypi` deployment before uploading to [PyPI](https://pypi.org/project/crypto-scanner-bot/).

A version number can only be published once. Hosts pin a version, so nothing reaches a live bot until a host moves to the new release.
