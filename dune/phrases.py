"""Загрузка и выбор случайных реплик Дюны."""

from __future__ import annotations

import json
import random
from pathlib import Path
from string import Formatter


class PhraseFileError(ValueError):
    """Файл фраз отсутствует, повреждён или заполнен неверно."""


_ALLOWED_FIELDS = {"user", "duration", "reason"}


class PhraseBook:
    def __init__(self, categories: dict[str, list[str]]) -> None:
        self.categories = categories

    @classmethod
    def load(cls, path: Path) -> "PhraseBook":
        if not path.is_file():
            raise PhraseFileError(f"Не найден файл фраз: {path}")

        try:
            with path.open("r", encoding="utf-8") as file:
                raw = json.load(file)
        except (OSError, json.JSONDecodeError) as error:
            raise PhraseFileError(f"Не удалось прочитать {path}: {error}") from error

        if not isinstance(raw, dict):
            raise PhraseFileError(
                "Верхний уровень phrases.json должен быть JSON-объектом."
            )

        categories: dict[str, list[str]] = {}
        for category in ("warn", "mute"):
            phrases = raw.get(category)
            if not isinstance(phrases, list) or not phrases:
                raise PhraseFileError(
                    f"Категория {category!r} должна содержать хотя бы одну фразу."
                )

            clean_phrases: list[str] = []
            for index, phrase in enumerate(phrases, start=1):
                if not isinstance(phrase, str) or not phrase.strip():
                    raise PhraseFileError(
                        f"Пустая или некорректная фраза: {category}[{index}]."
                    )
                try:
                    fields = {
                        field_name
                        for _, field_name, _, _ in Formatter().parse(phrase)
                        if field_name is not None
                    }
                except ValueError as error:
                    raise PhraseFileError(
                        f"Ошибка шаблона в {category}[{index}]: {error}"
                    ) from error

                unknown_fields = fields - _ALLOWED_FIELDS
                if unknown_fields:
                    raise PhraseFileError(
                        f"Неизвестные подстановки в {category}[{index}]: {', '.join(sorted(unknown_fields))}."
                    )
                if "user" not in fields:
                    raise PhraseFileError(
                        f"В каждой фразе {category}[{index}] должна быть подстановка {{user}}."
                    )
                clean_phrases.append(phrase.strip())

            categories[category] = clean_phrases

        return cls(categories)

    def choose(self, category: str) -> str:
        """Выбирает шаблон, чтобы вызывающий код мог проверить его подстановки."""
        return random.choice(self.categories[category])

    @staticmethod
    def uses_field(template: str, field_name: str) -> bool:
        """Проверяет, использует ли фраза подстановку, не завися от её формата."""
        return any(
            current_name == field_name
            for _, current_name, _, _ in Formatter().parse(template)
            if current_name is not None
        )

    @staticmethod
    def render(
        template: str, *, user: str, duration: str = "", reason: str = ""
    ) -> str:
        """Подставляет значения в заранее проверенный шаблон фразы."""
        return template.format(user=user, duration=duration, reason=reason)

    def pick(
        self, category: str, *, user: str, duration: str = "", reason: str = ""
    ) -> str:
        """Выбирает и сразу форматирует случайную фразу."""
        template = self.choose(category)
        return self.render(template, user=user, duration=duration, reason=reason)
