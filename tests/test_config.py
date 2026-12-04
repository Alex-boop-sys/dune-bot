import pytest

from dune.config import ConfigError, Settings


def _set_valid_environment(monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "example-token")
    monkeypatch.setenv("GUILD_ID", "111111111111111111")
    monkeypatch.setenv("MODERATOR_IDS", "222222222222222222,333333333333333333")
    monkeypatch.setenv("DEFAULT_CHANNEL_ID", "444444444444444444")
    monkeypatch.setenv("LOG_CHANNEL_ID", "555555555555555555")
    monkeypatch.setenv("MUTE_DEFAULT_DURATION", "10m")


def test_settings_load_expected_paths_and_default_mute(tmp_path, monkeypatch):
    _set_valid_environment(monkeypatch)

    settings = Settings.load(tmp_path)

    assert settings.guild_id == 111111111111111111
    assert settings.moderator_ids == frozenset({222222222222222222, 333333333333333333})
    assert settings.mute_default_seconds == 600
    assert settings.database_path == tmp_path / "data" / "dune.sqlite3"
    assert settings.phrases_path == tmp_path / "resources" / "phrases.json"


def test_settings_reject_same_public_and_private_channels(tmp_path, monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.setenv("LOG_CHANNEL_ID", "444444444444444444")

    with pytest.raises(ConfigError, match="должны быть разными"):
        Settings.load(tmp_path)


def test_settings_reject_invalid_default_mute(tmp_path, monkeypatch):
    _set_valid_environment(monkeypatch)
    monkeypatch.setenv("MUTE_DEFAULT_DURATION", "40d")

    with pytest.raises(ConfigError, match="28 дней"):
        Settings.load(tmp_path)
