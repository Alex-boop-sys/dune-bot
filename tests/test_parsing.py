import pytest

from dune.command_parser import (
    CommandUsageError,
    parse_moderation_arguments,
    parse_optional_target,
)
from dune.parsing import (
    normalize_text,
    parse_channel_id,
    parse_dune_command,
    parse_duration,
    parse_user_id,
)


def test_parse_dune_command():
    assert parse_dune_command("Дюна варн <@123> причина") == ("варн", "<@123> причина")
    assert parse_dune_command("обычное сообщение") is None


def test_parse_duration_units():
    assert parse_duration("10m") == 600
    assert parse_duration("2h") == 7200
    assert parse_duration("1д") == 86400
    assert parse_duration("1w") == 604800


@pytest.mark.parametrize("value", ["0m", "29d", "abc", "-1h"])
def test_parse_duration_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        parse_duration(value)


def test_parse_discord_mentions_and_ids():
    assert parse_user_id("<@123>") == 123
    assert parse_user_id("<@!456>") == 456
    assert parse_user_id("789") == 789
    assert parse_user_id("@someone") is None
    assert parse_channel_id("<#987>") == 987
    assert parse_channel_id("#654") == 654


def test_normalize_text():
    assert normalize_text("  ЁЖ   ТЕСТ ") == "еж тест"


def test_parse_moderation_arguments_with_channel_and_reason():
    args = parse_moderation_arguments(
        "<@123> 10m <#456> флуд в чате",
        is_mute=True,
        known_channel_ids={456},
    )
    assert args.target_id == 123
    assert args.duration_seconds == 600
    assert args.channel_id == 456
    assert args.reason == "флуд в чате"


def test_parse_numeric_channel_id_from_guild_cache():
    args = parse_moderation_arguments(
        "123 10m 456 причина",
        is_mute=True,
        known_channel_ids={456},
    )
    assert args.target_id == 123
    assert args.channel_id == 456
    assert args.reason == "причина"


def test_parse_optional_target():
    assert parse_optional_target("") is None
    assert parse_optional_target("<@123>") == 123
    with pytest.raises(CommandUsageError):
        parse_optional_target("123 another")


def test_invalid_mute_duration_is_a_command_error():
    with pytest.raises(CommandUsageError, match="28 дней"):
        parse_moderation_arguments("123 40d", is_mute=True)
