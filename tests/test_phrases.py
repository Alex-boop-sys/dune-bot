import json

import pytest

from dune.phrases import PhraseBook, PhraseFileError


def test_load_and_render_phrase_book(tmp_path):
    path = tmp_path / "phrases.json"
    path.write_text(
        json.dumps(
            {
                "warn": ["{user}, предупреждение!"],
                "mute": ["{user}, мут на {duration}. Причина: {reason}"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    book = PhraseBook.load(path)
    assert book.pick("warn", user="<@123>") == "<@123>, предупреждение!"
    assert book.pick("mute", user="<@123>", duration="10 минут", reason="флуд") == (
        "<@123>, мут на 10 минут. Причина: флуд"
    )


def test_phrase_requires_user_placeholder(tmp_path):
    path = tmp_path / "phrases.json"
    path.write_text(
        json.dumps({"warn": ["Нарушение"], "mute": ["{user}, мут"]}),
        encoding="utf-8",
    )
    with pytest.raises(PhraseFileError):
        PhraseBook.load(path)


def test_phrase_rejects_unknown_placeholder(tmp_path):
    path = tmp_path / "phrases.json"
    path.write_text(
        json.dumps({"warn": ["{user}, {unknown}"], "mute": ["{user}, мут"]}),
        encoding="utf-8",
    )
    with pytest.raises(PhraseFileError):
        PhraseBook.load(path)


def test_phrasebook_detects_reason_placeholder_with_format_spec():
    template = "{user}, причина: {reason!s}"
    assert PhraseBook.uses_field(template, "reason") is True
    assert PhraseBook.uses_field(template, "duration") is False
