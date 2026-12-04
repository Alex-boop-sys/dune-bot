"""Небольшие функции разбора команд и длительности мута.

Здесь нет Discord-зависимостей: функции легко проверять отдельными тестами.
"""

from __future__ import annotations

import re
import unicodedata

DUNE_COMMAND_RE = re.compile(
    r"^\s*дюна\s+(?P<command>\S+)(?:\s+(?P<rest>[\s\S]*))?\s*$",
    re.IGNORECASE,
)

_DURATION_RE = re.compile(
    r"^(?P<amount>\d+)\s*(?P<unit>m|min|м|мин|h|hr|ч|час|d|д|дн|w|нед)$", re.IGNORECASE
)
_USER_MENTION_RE = re.compile(r"^<@!?(\d+)>$")
_CHANNEL_MENTION_RE = re.compile(r"^<#(\d+)>$")


def normalize_text(value: str) -> str:
    """Нормализует текст для сравнения: регистр, Unicode, ё/е и пробелы."""
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(value.split())


def parse_duration(value: str) -> int:
    """Преобразует 10m / 2ч / 1д в секунды. Максимум — 28 дней."""
    match = _DURATION_RE.fullmatch(value.strip())
    if not match:
        raise ValueError("Неверный формат времени. Примеры: 10m, 2h, 1d, 1w.")

    amount = int(match.group("amount"))
    if amount <= 0:
        raise ValueError("Длительность должна быть больше нуля.")

    unit = match.group("unit").casefold()
    if unit in {"m", "min", "м", "мин"}:
        multiplier = 60
    elif unit in {"h", "hr", "ч", "час"}:
        multiplier = 60 * 60
    elif unit in {"d", "д", "дн"}:
        multiplier = 24 * 60 * 60
    else:  # w / нед
        multiplier = 7 * 24 * 60 * 60

    seconds = amount * multiplier
    if seconds > 28 * 24 * 60 * 60:
        raise ValueError("Discord позволяет выдавать Timeout максимум на 28 дней.")
    return seconds


def parse_dune_command(content: str) -> tuple[str, str] | None:
    """Возвращает название команды и её аргументы, если текст начинается с «Дюна»."""
    match = DUNE_COMMAND_RE.match(content)
    if not match:
        return None
    return match.group("command").casefold(), (match.group("rest") or "").strip()


def parse_user_id(token: str) -> int | None:
    """Принимает Discord-упоминание пользователя или его числовой ID."""
    token = token.strip()
    mention_match = _USER_MENTION_RE.fullmatch(token)
    if mention_match:
        return int(mention_match.group(1))
    if token.isdecimal():
        return int(token)
    return None


def parse_channel_id(token: str) -> int | None:
    """Принимает упоминание канала, #ID или числовой ID канала."""
    token = token.strip()
    mention_match = _CHANNEL_MENTION_RE.fullmatch(token)
    if mention_match:
        return int(mention_match.group(1))
    if token.startswith("#") and token[1:].isdecimal():
        return int(token[1:])
    if token.isdecimal():
        return int(token)
    return None
