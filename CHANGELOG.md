# Changelog

## [1.6.5](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.6.4...v1.6.5) (2026-12-31)


### Bug Fixes

* sell tokens that never go up, and keep some profit once the trailing stop starts ([#173](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/173)) ([3d1e375](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/3d1e3758111ce3e74f6ad1aa96290bc1f3a95ac5))

## [1.6.4](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.6.3...v1.6.4) (2026-12-30)


### Bug Fixes

* buys on Aerodrome Slipstream pools no longer run out of gas ([#171](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/171)) ([9131a24](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/9131a245207f516ba2a5b9fb1d76c9dab2169a1a))

## [1.6.3](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.6.2...v1.6.3) (2026-12-28)


### Bug Fixes

* Overview shows only the mode in use ([#168](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/168)) ([8f0c408](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/8f0c408ccbf746abf16de93d1484f63b366854dc))

## [1.6.2](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.6.1...v1.6.2) (2026-12-27)


### Bug Fixes

* clearer Overview, Positions and Tokens pages ([#166](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/166)) ([386dd1a](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/386dd1af7c642ff38a80a5f67ace6345e887d8e6))

## [1.6.1](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.6.0...v1.6.1) (2026-12-27)


### Bug Fixes

* call it the Token Monitor everywhere ([#164](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/164)) ([4f723f9](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/4f723f9ed4142604125304365a2ec91243b1a704))

## [1.6.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.5.3...v1.6.0) (2026-12-26)


### Features

* pick a token again days after it closed, and keep what each pick was made on ([#163](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/163)) ([a96d92a](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/a96d92ac4fc38c7dbb2324581e84e1530cafa919))


### Dependencies

* **deps-dev:** bump the python group across 1 directory with 2 updates ([#156](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/156)) ([7849f9e](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/7849f9e4ee9d817fe71637a4af23aadf25376070))

## [1.5.3](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.5.2...v1.5.3) (2026-12-26)


### Bug Fixes

* fewer false errors, local dates, and the exchange on each position ([#159](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/159)) ([a4a85e4](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/a4a85e4e145c071582be2819a4d7941e0b5ebaaa))

## [1.5.2](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.5.1...v1.5.2) (2026-12-23)


### Bug Fixes

* a run that can't read the ETH price is skipped instead of rejecting every token ([2b3f8e4](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/2b3f8e40520e7ab74ffba07c0aa88551328d1046))
* a v4 sale that isn't confirmed yet stays open, and trades save taxes exactly ([2b3f8e4](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/2b3f8e40520e7ab74ffba07c0aa88551328d1046))
* removing a Watch pick no longer counts as a Live sale ([2b3f8e4](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/2b3f8e40520e7ab74ffba07c0aa88551328d1046))

## [1.5.1](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.5.0...v1.5.1) (2026-12-22)


### Bug Fixes

* cancelling a popup stops the loading bar; the Install button no longer makes the header jump ([#154](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/154)) ([61fc316](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/61fc316a9e0548fc38c050a58e7982653625b2a4))

## [1.5.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.4.0...v1.5.0) (2026-12-20)


### Features

* loading bar, a line round what you tapped, and pull to refresh on every page ([#147](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/147)) ([6879a7d](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/6879a7d1dbbd5672d59b1a17746fe9cfcabedf35))

## [1.4.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.3.0...v1.4.0) (2026-12-18)


### Features

* Trending is the only monitor everywhere: no Found by, one set of stats, source column dropped ([#144](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/144)) ([4ef9595](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/4ef9595153f1e4053baf09149441b3c50b345db1))

## [1.3.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.2.2...v1.3.0) (2026-12-18)


### Features

* locked header, back arrow, All OK hidden while alerts are kept, faster Health ([#142](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/142)) ([8e0d905](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/8e0d9050061fd49bd937f60761a84a0445c4819c))

## [1.2.2](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.2.1...v1.2.2) (2026-12-18)


### Bug Fixes

* Health triangle turns yellow while alerts are kept, and Recent Alerts sit above the health check ([#139](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/139)) ([1a46671](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/1a4667170e6857f59a7eca1189cb773e024afef6))

## [1.2.1](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.2.0...v1.2.1) (2026-12-18)


### Bug Fixes

* Trending finds older Uniswap v4 pools and works within Alchemy's log limit ([#137](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/137)) ([a16c81f](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/a16c81f53267820d776a29554543a8aeec3bb073))

## [1.2.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.1.0...v1.2.0) (2026-12-17)


### Features

* Trending also reads GeckoTerminal's trending pools from the last hour ([#133](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/133)) ([37eee8a](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/37eee8add4b7d9124c4bf48245c9c9bc014cd9fd))
* Trending buys and sells on Aerodrome Slipstream ([#135](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/135)) ([5f69b89](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/5f69b898249b38367ffe3dfdfe37d85bceb3ee1a))

## [1.1.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.0.1...v1.1.0) (2026-12-17)


### Features

* Trending skips big established tokens and gives picks 6 hours before calling them dead ([#131](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/131)) ([5aa609c](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/5aa609c766b2e65c90459a68f0325da045999d04))

## [1.0.1](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/v1.0.0...v1.0.1) (2026-12-17)


### Bug Fixes

* tokens whose owner can change balances show as Risky Owner, not Honeypot ([#128](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/128)) ([16174ba](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/16174ba2af170fe79254d41b29ff86f509b1b12e))

## [1.0.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/beta-3.1.0...v1.0.0) (2026-12-16)

First main release of Crypto Scanner: a website that watches the busiest pools on Base and buys tokens with strong momentum, on Uniswap V2, V3, V4 and Aerodrome. It runs on its own or inside a host app like yarco.

### Highlights

* Trending Token Monitor with Off, Watch and Live modes
* Checks before every buy: real liquidity, contract security and taxes, big holders, honeypot risk, and a simulated sale
* Sells on take-profit, stop-loss, trailing stop, rug, dead token or max hold, and can sell half at a set gain
* Positions judged by what a sale would really return
* Its own health check with alerts, and 30 days of history kept tidy automatically
* Its own login with fingerprint per device and phone notifications, or the host's login when inside an app
* Installable as an app on phones

Earlier versions were the beta: see `beta-1.0.0` … `beta-3.1.0`.

## Beta (before 1.0.0)

Everything before 1.0.0 was the beta. Its GitHub releases are tagged beta-<version>, and 2.0.0 to 3.1.0 are yanked on PyPI (earlier ones were released as pair-scanner-bot).

### [beta 3.1.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/beta-3.0.0...beta-3.1.0) (2026-12-16)


#### Features

* alerts kept in scanner_settings, and a tile note while alerts wait ([#120](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/120)) ([ac42775](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/ac42775bfb98394e93a06ae55795a34f406716b8))

### [beta 3.0.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/beta-2.1.1...beta-3.0.0) (2026-12-15)


#### ⚠ BREAKING CHANGES

* `start_scanner_bot`, `stop_scanner_bot`, `scanner_block`, `balances_block`, `handle_button` and `handle_text_input` are replaced by `start_scanner`, `stop_scanner`, `crypto_tile` and `crypto_today`. `BOT_TOKEN`, `OWNER_ID`, `ALERTS_CHAT_ID` and `WEBSITE_URL` are no longer read; `SECRET_KEY` is required, and `PASSWORD_HASH` when run on its own. The New Token Monitor, the factory watchers, the alert switches and the new-pair settings are gone (removed from the database on start); `scanner_modes()` only reports `trending`. A `scanner_alerts` table is created on start.

#### Features

* Trending-only website on Uniswap V2/V3/V4 and Aerodrome, no Telegram ([#113](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/113)) ([fb92262](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/fb922626c3afb8f4a5c693ebe5a53a25e2086068))

### [beta 2.1.1](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/beta-2.1.0...beta-2.1.1) (2026-11-30)


#### Bug Fixes

* **deps:** allow sentry-sdk 3 ([#111](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/111)) ([d9f9bfc](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/d9f9bfc9488476dc29c973ea703cf0ff2d072115))

### [beta 2.1.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/beta-2.0.0...beta-2.1.0) (2026-11-30)


#### Features

* sell positions held longer than a max hold time ([#110](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/110)) ([bb99a5a](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/bb99a5a3a60d47d38111e155d1107144c19e394d))


#### Bug Fixes

* only count tokens past their audit cooldown as a backlog ([#108](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/108)) ([733b62c](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/733b62c91e3b80bb13cebd428155284dc2c44cea))


#### Dependencies

* **deps-dev:** bump ruff from 0.17.5 to 0.17.6 in the python group ([#73](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/73)) ([543a44d](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/543a44df1c965c510926a350192802618f4b3822))

### [beta 2.0.0](https://github.com/Adz1DoubleD/crypto-scanner-bot/compare/beta-1.9.3...beta-2.0.0) (2026-11-29)


#### ⚠ BREAKING CHANGES

* renamed table, settings and scanner_modes() keys.
* renamed settings and scanner_modes() key.
* new package and import name.
* new package and import name.

#### Features

* call the pairs monitor new_tokens in settings and buttons ([#103](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/103)) ([0e9246c](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/0e9246c7c42538f4cf161d7c20cc9e0cd5ae5cbf))
* keep watch-mode picks out of Telegram unless Watch Alerts is on ([#105](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/105)) ([36b6136](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/36b61360fbd2b65ede8dcf22554458dece7b4ab2))
* New and Trending monitors, under Tokens headers ([#104](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/104)) ([b53cc7b](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/b53cc7bcfd3bb0139d969998183a51170efa0aa7))
* rename to crypto-scanner-bot, shown as Crypto Scanner ([#100](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/100)) ([23248c7](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/23248c7c94f10238b3c05ca5de99711bb5538218))
* rename to crypto-token-scanner and call Pairs New Tokens ([#98](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/98)) ([41a6d24](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/41a6d240d3f011b386f78d57e9202560e6aee562))


#### Bug Fixes

* check watch picks every 5 min and skip the gas call on quotes ([#96](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/96)) ([000eecd](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/000eecd95d2d0652094fdc74f6431245512205d4))
* say Tokens on the export and clear buttons and in website addresses ([#102](https://github.com/Adz1DoubleD/crypto-scanner-bot/issues/102)) ([c4ecdc1](https://github.com/Adz1DoubleD/crypto-scanner-bot/commit/c4ecdc1bbdca91a55edb889df43f189556b12e6c))

### [beta 1.9.3](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.9.2...beta-1.9.3) (2026-11-29)


#### Bug Fixes

* treat daily, quota and payment limits like monthly ones ([#94](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/94)) ([d4006a3](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/d4006a3dcce052108c5e861750f12bc4a007271f))

### [beta 1.9.2](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.9.1...beta-1.9.2) (2026-11-29)


#### Bug Fixes

* skip a node at its monthly limit for 24h ([#92](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/92)) ([2d0c471](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/2d0c4716e80e390ef26d85efa0292d1051d7b375))

### [beta 1.9.1](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.9.0...beta-1.9.1) (2026-11-29)


#### Bug Fixes

* skip an RPC node for hours once it hits its monthly limit ([#90](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/90)) ([6c98a3f](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/6c98a3fb428d684cb1a181e8925f5250c7cc8ad1))

### [beta 1.9.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.8.0...beta-1.9.0) (2026-11-29)


#### Features

* add a website for the scanner's owner ([#88](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/88)) ([2f5fe5a](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/2f5fe5a79d5367c28e3db5afd5f1edc0b9cbdd7e))

### [beta 1.8.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.7.0...beta-1.8.0) (2026-11-28)


#### Features

* sell-check v4 picks and track them as pretend positions ([#86](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/86)) ([38bbee4](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/38bbee46cd8200aec1c6f00d7d17554b72a4f138))

### [beta 1.7.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.6.0...beta-1.7.0) (2026-11-28)


#### Features

* reject spam token names ([#84](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/84)) ([ab92205](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/ab922055ee8f17c6e5c931c830033595e7d1287a))

### [beta 1.6.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.5.1...beta-1.6.0) (2026-11-27)


#### Features

* watch new Uniswap v4 pools (watch-only) ([#82](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/82)) ([fd7ce43](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/fd7ce432064c4bf25c135e967af8fab9cec4ccde))

### [beta 1.5.1](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.5.0...beta-1.5.1) (2026-11-27)


#### Bug Fixes

* stop calling established tokens honeypots ([#80](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/80)) ([4c1740c](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/4c1740cafc5c8633b332e1cce86f0df1f8e02a3d))

### [beta 1.5.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.4.6...beta-1.5.0) (2026-11-26)


#### Features

* clearer health alerts with counts ([#78](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/78)) ([ed3403a](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/ed3403a738c282f747b3922b408b149b56ef036e))

### [beta 1.4.6](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.4.5...beta-1.4.6) (2026-11-26)


#### Bug Fixes

* stop checking pools that have no liquidity ([#76](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/76)) ([9887bb8](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/9887bb8b35286d1887b592b4554c55890d1d570f))

### [beta 1.4.5](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.4.4...beta-1.4.5) (2026-11-24)


#### Bug Fixes

* switch RPC on rate limits, poll for pairs every 30s, hide API keys in alerts, and retry unchecked sells ([#74](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/74)) ([213a50a](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/213a50a7afc5d7959289f8e3987bc1ff4a663b21))

### [beta 1.4.4](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.4.3...beta-1.4.4) (2026-11-20)


#### Bug Fixes

* head the brief dashboard summary '🤖 Token Scanner' ([#68](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/68)) ([33233f9](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/33233f9d555929c4bb28ce7a3e2e1df19de1ca86))
* keep the pairs watcher within free RPC log limits ([#71](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/71)) ([7dda8a7](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/7dda8a79b64a932d44dc949e5bc52164e6b59286))

### [beta 1.4.3](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.4.2...beta-1.4.3) (2026-11-20)


#### Bug Fixes

* (dashboard): refine stat_text handling for brief mode ([d9309c8](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/d9309c809238ca0ae3e87176d0039c0956699809))

### [beta 1.4.2](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.4.1...beta-1.4.2) (2026-11-20)


#### Bug Fixes

* refactor(dashboard): enhance stat_text formatting and brief mode output ([4c7f38c](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/4c7f38c21d8cdc699e6c6cb4505d506814908a06))

### [beta 1.4.1](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.4.0...beta-1.4.1) (2026-11-20)


#### Bug Fixes

* refactor(dashboard): simplify stat_text generation and improve brief mode handling ([062e182](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/062e182003a8e6560ef12a82782287618c9fddbc))

### [beta 1.4.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.3.0...beta-1.4.0) (2026-11-19)


#### Features

* document and type the public functions, and add scanner_modes() ([#53](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/53)) ([d7f9cce](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/d7f9cced4b9ecca0590c5de93c401601bc09af6a))
* sell rules use what a sale would really return, and Watch picks are followed ([#51](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/51)) ([7f097d6](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/7f097d6c95a7bfae8a02f8d1693f6955a1381966))
* the dashboard is the scanner's home screen ([#56](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/56)) ([7111a12](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/7111a12740d732bbd06481de418f16ded6cd0ee7))


#### Documentation

* describe real sale quotes, followed Watch picks and the Strategy checks ([#57](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/57)) ([cc51d3a](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/cc51d3a44aa463a18084b0012475dfdf81f6a2b3))

### [beta 1.3.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.2.0...beta-1.3.0) (2026-11-19)


#### Features

* safer Strategy buys, and a health check for the Strategy side ([#49](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/49)) ([b4cbca7](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/b4cbca7e2ba3ed5515ac329be5f1b202b60a916a))

### [beta 1.2.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.1.0...beta-1.2.0) (2026-11-19)


#### Features

* a switch per alert type, and losses shown on their own ([#44](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/44)) ([bc9f856](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/bc9f8566b6e8bd324717a5642bc37c34c1dcf0a2))
* a total for both monitors on the dashboard, and P&L per monitor ([#46](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/46)) ([1dfd29a](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/1dfd29a6fbe7b998e69dce55f00139140e721df6))
* sell half once a position is up 30% ([#42](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/42)) ([2687fcf](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/2687fcf5d5f848f589c3dd09a3d1dcb14a745c7a))
* start the trailing stop earlier, and reject tokens with one big holder ([#40](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/40)) ([140de8b](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/140de8bd8ca64a8070842df78950e3ff86a00484))
* stats per monitor, would-buy counts, and every loss in the P&L ([#45](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/45)) ([dd0ee6c](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/dd0ee6cb07a9b7717947878996eca4b143974642))

### [beta 1.1.0](https://github.com/Adz1DoubleD/pair-scanner-bot/compare/beta-1.0.0...beta-1.1.0) (2026-11-19)


#### Features

* a mode for each monitor ([#38](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/38)) ([c714caa](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/c714caa7dd2d6c6a51770553d92861936c9a38ca))
* Off, Watch and Live modes, and health alerts that say it once ([#36](https://github.com/Adz1DoubleD/pair-scanner-bot/issues/36)) ([f5eb528](https://github.com/Adz1DoubleD/pair-scanner-bot/commit/f5eb528ef87b4150ee919d7c9728e0ac8d3dbbe9))

### beta 1.0.0 (2026-11-19)

First public release.

#### Features

* Watches the Uniswap V2, Uniswap V3 and Aerodrome factories on Base for new pools paired with WETH.
* Audits each pair: liquidity, liquidity-to-market-cap ratio, locked LP, taxes, contract security (GoPlus), honeypot risk (honeypot.is) and a simulated sale.
* Watch-only by default. Buys only after you turn trading on, confirm it, and set a private key.
* Sells on take-profit, stop-loss, trailing stop, a liquidity drop, a dead token, or a honeypot appearing later.
* Optional strategy monitor that buys established pools with strong one-hour momentum.
* Telegram screens for the dashboard, pairs, positions, wallet balances on Base and Ethereum, health, settings, and CSV exports.
* Its own health check: RPCs, wallet balance, database and the pairs feed, with alerts only when something is wrong, and an automatic archive clean-up as the database fills.
* Test mode for trying the screens with no background jobs and no trades.
* Runs on its own, or inside another python-telegram-bot application, on its own bot or the host's.
