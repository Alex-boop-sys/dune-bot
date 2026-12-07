from dune.word_filter import find_blocked_word, find_blocked_content


def test_word_match_ignores_case_and_yo():
    assert find_blocked_word("ЭТО ЁЖИК", ["ежик"]) == "ежик"
    assert find_blocked_word("плохое СЛОВО!", ["плохое слово"]) == "плохое слово"


def test_word_match_uses_word_boundaries():
    words = ["дурак"]
    assert find_blocked_word("Ты дурак!", words) == "дурак"
    assert find_blocked_word("дураки", words) is None
    assert find_blocked_word("предурак", words) is None


def test_empty_text_and_empty_words():
    assert find_blocked_word("", ["слово"]) is None
    assert find_blocked_word("обычный текст", []) is None


def test_multiple_spaces_in_phrase():
    assert find_blocked_word("это плохое     слово", ["плохое слово"]) == "плохое слово"


def test_blocked_attachment_filename_is_detected():
    assert find_blocked_content(
        "Смотри сюда",
        ["forbidden_animation"],
        attachment_names=["forbidden_animation.gif"],
    ) == ("forbidden_animation", "имени вложения")


def test_blocked_file_extension_is_detected():
    assert find_blocked_content(
        "",
        ["gif"],
        attachment_names=["reaction.gif"],
    ) == ("gif", "имени вложения")


def test_blocked_media_domain_in_message_url():
    assert find_blocked_content(
        "https://tenor.com/view/funny-cat-123",
        ["tenor.com"],
    ) == ("tenor.com", "ссылке")


def test_blocked_media_url_from_embed():
    assert find_blocked_content(
        "Посмотри на это",
        ["giphy.com"],
        media_urls=["https://giphy.com/gifs/example"],
    ) == ("giphy.com", "ссылке")


def test_normal_text_is_checked_before_attachment():
    assert find_blocked_content(
        "запрещённый текст",
        ["запрещённый", "bad.gif"],
        attachment_names=["bad.gif"],
    ) == ("запрещённый", "тексте сообщения")


def test_normal_attachment_and_link_are_allowed():
    assert (
        find_blocked_content(
            "Обычное сообщение",
            ["forbidden"],
            attachment_names=["normal.png"],
            media_urls=["https://example.com/normal.gif"],
        )
        is None
    )


def test_url_trailing_punctuation_does_not_prevent_match():
    assert find_blocked_content(
        "Вот ссылка: https://tenor.com/view/funny!",
        ["tenor.com"],
    ) == ("tenor.com", "ссылке")


def test_attachment_underscore_is_treated_as_separator():
    assert find_blocked_content(
        "",
        ["badword"],
        attachment_names=["badword_file.gif"],
    ) == ("badword", "имени вложения")
