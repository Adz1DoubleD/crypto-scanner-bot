import pytest

from crypto_scanner.settings import OPTION_DEFAULTS, SETTINGS, option_value, setup


def test_printing_settings_never_shows_secrets(monkeypatch):
    monkeypatch.setattr(SETTINGS, "private_key", "0x" + "ab" * 32)
    monkeypatch.setattr(SETTINGS, "secret_key", "secret-token")
    monkeypatch.setattr(SETTINGS, "password_hash", "scrypt$hash-secret")
    monkeypatch.setattr(SETTINGS, "db_url", "mysql://u:p@h/db")
    monkeypatch.setattr(SETTINGS, "alchemy_api_key", "alchemy-secret")

    shown = repr(SETTINGS)

    for secret in ("ab" * 32, "secret-token", "hash-secret", "u:p@h", "alchemy-secret"):
        assert secret not in shown
    assert "'private_key': '***'" in shown
    assert SETTINGS.wallet_address in shown


def test_setup_reads_the_environment_then_options(monkeypatch):
    monkeypatch.setenv("PASSWORD_HASH", "scrypt$42")
    monkeypatch.setenv("TIMEZONE", "UTC")

    setup(timezone="Europe/Paris")

    assert SETTINGS.password_hash == "scrypt$42"
    assert SETTINGS.timezone == "Europe/Paris"


def test_a_host_prefix_reads_only_the_prefixed_names(monkeypatch):
    monkeypatch.setattr(SETTINGS, "db_url", None)
    monkeypatch.setattr(SETTINGS, "wallet_address", None)
    monkeypatch.setenv("DB_URL", "mysql://host-own/db")
    monkeypatch.setenv("SCANNER_WALLET_ADDRESS", "0xabc")

    setup("SCANNER_")

    assert SETTINGS.db_url is None
    assert SETTINGS.wallet_address == "0xabc"
    assert SETTINGS.env_prefix == "SCANNER_"


def test_setup_rejects_unknown_options():
    with pytest.raises(TypeError, match="wallet"):
        setup(wallet="0x1")


def test_new_installs_start_off_with_cautious_limits():
    assert OPTION_DEFAULTS["trending_mode"] == 0
    assert not any(name.startswith(("new_", "v4_")) for name in OPTION_DEFAULTS)
    assert OPTION_DEFAULTS["buy_amount_eth"] <= 0.001
    assert OPTION_DEFAULTS["max_positions"] <= 3
    assert OPTION_DEFAULTS["min_eth_balance"] > 0


@pytest.mark.parametrize(
    "name,raw,expected",
    [
        ("max_positions", "4", 4),
        ("max_positions", "4.0", 4),
        ("buy_amount_eth", "0.002", 0.002),
        ("trending_mode", "2", 2),
        ("slippage", "not a number", 5.0),
        ("slippage", None, 5.0),
    ],
)
def test_option_values_keep_their_type(name, raw, expected):
    value = option_value(name, raw)
    assert value == expected
    assert type(value) is type(OPTION_DEFAULTS[name])


def test_a_host_can_pass_its_login_and_alerts(monkeypatch):
    def signed_in(request):
        return True

    async def notify(text):
        return None

    setup("SCANNER_", signed_in=signed_in, login_url="/login", notify=notify)

    assert SETTINGS.signed_in is signed_in and SETTINGS.notify is notify
    assert SETTINGS.login_url == "/login"
