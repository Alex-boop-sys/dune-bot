from dune.word_filter import find_blocked_word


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
