from dune.database import Database


def test_database_actions_and_stats(tmp_path):
    database = Database(tmp_path / "test.sqlite3")
    try:
        database.add_action("warn", target_id=10, moderator_id=20)
        database.add_action("mute", target_id=10, moderator_id=20, duration_seconds=600)
        database.add_action("warn", target_id=10, moderator_id=20, status="failed")

        assert database.get_stats(10) == {"warns": 1, "mutes": 1, "auto_deletes": 0}
        assert len(database.get_actions(target_id=10)) == 3
    finally:
        database.close()


def test_blocked_word_add_remove_is_case_insensitive(tmp_path):
    database = Database(tmp_path / "test.sqlite3")
    try:
        assert database.add_blocked_word("Ёжик", 20) is True
        assert database.add_blocked_word("ежик", 20) is False
        assert database.get_blocked_words() == ["Ёжик"]
        assert database.remove_blocked_word("ЕЖИК") == "Ёжик"
        assert database.get_blocked_words() == []
    finally:
        database.close()
