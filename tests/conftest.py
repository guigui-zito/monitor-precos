import pytest


@pytest.fixture(autouse=True)
def no_real_services(monkeypatch):
    """.env never overrides a variable that is already set, so blanks keep a developer's
    production database and webhook out of the tests."""
    for name in ("DATABASE_URL", "DISCORD_WEBHOOK_URL", "ALERT_LANGUAGE", "PRICE_MONITOR_DB"):
        monkeypatch.setenv(name, "")
