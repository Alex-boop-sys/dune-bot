"""Поиск запрещённых слов и фраз без совпадений внутри других слов."""

from __future__ import annotations

import re

from dune.parsing import normalize_text


def find_blocked_word(message_text: str, blocked_words: list[str]) -> str | None:
    """Возвращает исходное запрещённое слово, если найдено совпадение.

    Сравнение нечувствительно к регистру; ё и е считаются одинаковыми.
    Запись "плохое слово" ищется как последовательность слов с пробелами.
    """
    normalized_message = normalize_text(message_text)
    if not normalized_message:
        return None

    for original_word in blocked_words:
        normalized_word = normalize_text(original_word)
        if not normalized_word:
            continue

        # Пробелы в многословной фразе допускают несколько пробелов или перенос строки.
        expression = re.escape(normalized_word).replace(r"\ ", r"\s+")
        pattern = re.compile(rf"(?<!\w){expression}(?!\w)", re.UNICODE)
        if pattern.search(normalized_message):
            return original_word

    return None
