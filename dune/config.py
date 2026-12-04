"""Загрузка и проверка настроек из .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from dune.parsing import parse_duration


class ConfigError(ValueError):
    """Ошибка конфигурации, которую нужно исправить до запуска бота."""


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f"В .env не задана обязательная переменная {name}.")
    return value


def _read_id(name: str) -> int:
    value = _required(name)
    if not value.isdecimal():
        raise ConfigError(f"Переменная {name} должна содержать числовой Discord ID.")
    return int(value)


def _read_id_list(name: str) -> frozenset[int]:
    raw = _required(name)
    parts = [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]
    if not parts or any(not part.isdecimal() for part in parts):
        raise ConfigError(
            f"{name}: укажите один или несколько числовых ID через запятую."
        )
    return frozenset(int(part) for part in parts)


@dataclass(frozen=True)
class Settings:
    """Все настройки, которые нужны приложению после старта."""

    root_dir: Path
    token: str
    guild_id: int
    moderator_ids: frozenset[int]
    default_channel_id: int
    log_channel_id: int
    mute_default_seconds: int
    database_path: Path
    phrases_path: Path
    logs_dir: Path

    @classmethod
    def load(cls, root_dir: Path | None = None) -> "Settings":
        root = (root_dir or Path(__file__).resolve().parent.parent).resolve()
        load_dotenv(root / ".env", override=False)

        token = _required("DISCORD_TOKEN")
        guild_id = _read_id("GUILD_ID")
        moderator_ids = _read_id_list("MODERATOR_IDS")
        default_channel_id = _read_id("DEFAULT_CHANNEL_ID")
        log_channel_id = _read_id("LOG_CHANNEL_ID")
        if default_channel_id == log_channel_id:
            raise ConfigError(
                "DEFAULT_CHANNEL_ID и LOG_CHANNEL_ID должны быть разными: "
                "публичные объявления и закрытый журнал разделяются."
            )

        duration_text = os.getenv("MUTE_DEFAULT_DURATION", "10m").strip() or "10m"
        try:
            mute_default_seconds = parse_duration(duration_text)
        except ValueError as error:
            raise ConfigError(f"Некорректный MUTE_DEFAULT_DURATION: {error}") from error

        return cls(
            root_dir=root,
            token=token,
            guild_id=guild_id,
            moderator_ids=moderator_ids,
            default_channel_id=default_channel_id,
            log_channel_id=log_channel_id,
            mute_default_seconds=mute_default_seconds,
            database_path=root / "data" / "dune.sqlite3",
            phrases_path=root / "resources" / "phrases.json",
            logs_dir=root / "logs",
        )
