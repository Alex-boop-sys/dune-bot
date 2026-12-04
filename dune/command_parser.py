"""Разбор аргументов текстовых команд Дюны."""

from __future__ import annotations

import re
from dataclasses import dataclass

from dune.parsing import parse_channel_id, parse_duration, parse_user_id


@dataclass
class ModerationArguments:
    target_id: int
    duration_seconds: int | None
    channel_id: int | None
    reason: str


class CommandUsageError(ValueError):
    pass


def split_tokens_with_spans(text: str) -> list[re.Match[str]]:
    return list(re.finditer(r"\S+", text))


def parse_moderation_arguments(
    rest: str, *, is_mute: bool, known_channel_ids: set[int] | None = None
) -> ModerationArguments:
    tokens = split_tokens_with_spans(rest)
    if not tokens:
        raise CommandUsageError("Укажи участника: упоминанием или числовым ID.")

    target_id = parse_user_id(tokens[0].group())
    if target_id is None:
        raise CommandUsageError(
            "Не понял участника. Используй настоящее упоминание Discord или ID."
        )

    duration_seconds: int | None = None
    channel_id: int | None = None
    reason_parts: list[str] = []

    for token_match in tokens[1:]:
        token = token_match.group()

        if is_mute and duration_seconds is None:
            # Похожие на длительность записи (например, 40d) должны давать
            # понятную ошибку, а не незаметно превращаться в текст причины.
            if re.fullmatch(
                r"\d+\s*(?:m|min|м|мин|h|hr|ч|час|d|д|дн|w|нед)", token, re.IGNORECASE
            ):
                try:
                    duration_seconds = parse_duration(token)
                except ValueError as error:
                    raise CommandUsageError(str(error)) from error
                continue

        candidate_channel_id = parse_channel_id(token)
        if candidate_channel_id is not None:
            # Упоминание канала однозначно считается каналом. Обычный числовой
            # ID считаем каналом, только если он есть среди каналов этого сервера.
            is_channel_mention = token.startswith("<#") or token.startswith("#")
            is_known_numeric_channel = token.isdecimal() and (
                (
                    known_channel_ids is not None
                    and candidate_channel_id in known_channel_ids
                )
                or len(token)
                >= 15  # Discord Snowflake обычно длиннее обычного числа в причине.
            )
            if is_channel_mention or is_known_numeric_channel:
                if channel_id is not None:
                    raise CommandUsageError(
                        "Можно указать только один канал для ответа."
                    )
                channel_id = candidate_channel_id
                continue
            reason_parts.append(token)
            continue

        reason_parts.append(token)

    return ModerationArguments(
        target_id=target_id,
        duration_seconds=duration_seconds,
        channel_id=channel_id,
        reason=" ".join(reason_parts).strip(),
    )


def parse_optional_target(rest: str) -> int | None:
    """Для статистики/журнала: пустая строка означает запрос по всему серверу."""
    if not rest.strip():
        return None
    first_token = rest.strip().split(maxsplit=1)[0]
    target_id = parse_user_id(first_token)
    if target_id is None or len(rest.strip().split(maxsplit=1)) > 1:
        raise CommandUsageError("Укажи только одно упоминание участника или его ID.")
    return target_id
