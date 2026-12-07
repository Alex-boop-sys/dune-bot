"""Поиск запрещённых слов, имён файлов и ссылок на медиа."""

from __future__ import annotations

import re

from dune.parsing import normalize_text

# Находим ссылки с http(s):// или www.
_MEDIA_URL_RE = re.compile(r"""(?i)\b(?:https?://|www\.)[^\s<>"']+""")

# Убираем знаки препинания, случайно попавшие в конец ссылки.
_URL_TRAILING_PUNCTUATION = ".,!?;:)]}"


def find_blocked_word(
    message_text: str,
    blocked_words: list[str],
) -> str | None:
    """Возвращает запрещённое слово или фразу при совпадении.

    Регистр не учитывается, ё и е считаются одинаковыми.
    Многословные фразы ищутся как последовательность слов.
    """

    normalized_message = normalize_text(message_text)

    if not normalized_message:
        return None

    for original_word in blocked_words:
        normalized_word = normalize_text(original_word)

        if not normalized_word:
            continue

        # Допускаем несколько пробелов внутри запрещённой фразы.
        expression = re.escape(normalized_word).replace(r"\ ", r"\s+")

        pattern = re.compile(
            rf"(?<!\w){expression}(?!\w)",
            re.UNICODE,
        )

        if pattern.search(normalized_message):
            return original_word

    return None


def _text_variants(value: str):
    """Возвращает оригинальный текст и вариант с разделителями.

    В именах файлов и URL подчёркивания часто заменяют пробелы.
    Например: bad_word.gif -> bad word.gif.
    """

    yield value

    separated = re.sub(r"[_-]+", " ", value)

    if separated != value:
        yield separated


def find_blocked_content(
    message_text: str,
    blocked_words: list[str],
    *,
    attachment_names: list[str] | tuple[str, ...] = (),
    media_urls: list[str] | tuple[str, ...] = (),
) -> tuple[str, str] | None:
    """Ищет запрещённое в тексте, именах вложений и URL.

    Возвращает:
        (найденное запрещённое слово, источник совпадения)

    Содержимое файлов не скачивается и не анализируется.
    """

    if not blocked_words:
        return None

    # 1. Обычный текст сообщения.
    # Ссылки временно убираем, чтобы отдельно указать источник совпадения.
    text_without_urls = _MEDIA_URL_RE.sub(" ", message_text or "")

    matched = find_blocked_word(
        text_without_urls,
        blocked_words,
    )

    if matched is not None:
        return matched, "тексте сообщения"

    # 2. Имена прикреплённых файлов.
    for filename in attachment_names:
        for candidate in _text_variants(filename):
            matched = find_blocked_word(
                candidate,
                blocked_words,
            )

            if matched is not None:
                return matched, "имени вложения"

    # 3. Ссылки, написанные пользователем.
    urls = [
        match.group(0).rstrip(_URL_TRAILING_PUNCTUATION)
        for match in _MEDIA_URL_RE.finditer(message_text or "")
    ]

    # 4. Ссылки из Discord Embed.
    urls.extend(url for url in media_urls if isinstance(url, str) and url)

    for url in urls:
        url = url.rstrip(_URL_TRAILING_PUNCTUATION)

        for candidate in _text_variants(url):
            matched = find_blocked_word(
                candidate,
                blocked_words,
            )

            if matched is not None:
                return matched, "ссылке"

    return None
