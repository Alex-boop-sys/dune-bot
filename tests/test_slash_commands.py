import logging

import discord

from dune.slash_commands import register_slash_commands


class DummySettings:
    guild_id = 123456789012345678
    moderator_ids = frozenset({111, 222})
    mute_default_seconds = 600


def test_registers_expected_slash_commands_and_word_subcommands():
    bot = discord.Client(intents=discord.Intents.none())
    register_slash_commands(bot, DummySettings(), logging.getLogger("test"))

    commands = {command.name: command for command in bot.tree.get_commands()}
    assert set(commands) == {
        "варн",
        "мут",
        "размут",
        "статистика",
        "журнал",
        "слова",
        "удалить",
        "помощь",
        "сказать",
        "анализ",
        "Анализ сообщения",
    }

    words_group = commands["слова"]
    words_subcommands = {command.name for command in words_group.commands}
    assert words_subcommands == {"добавить", "удалить", "список"}
    assert words_group.guild_only is True
    assert words_group.default_permissions.moderate_members is True

    analyze_command = commands["анализ"]
    assert analyze_command.guild_only is True
    assert analyze_command.default_permissions.moderate_members is True
    analyze_options = {option["name"]: option for option in analyze_command.to_dict(bot.tree)["options"]}
    assert set(analyze_options) == {"канал", "сообщение_id"}
    assert all(option["required"] is False for option in analyze_options.values())

    assert any(
        command.name == "Анализ сообщения"
        and command.type == discord.AppCommandType.message
        for command in commands.values()
    )

    say_command = commands["сказать"]
    assert say_command.guild_only is True
    assert say_command.default_permissions.moderate_members is True
    # Проверяем JSON-параметр, который discord.py отправляет в Discord API.
    say_option = say_command.to_dict(bot.tree)["options"][0]
    assert say_option["type"] == discord.AppCommandOptionType.string.value
    assert say_option["min_length"] == 1
    assert say_option["max_length"] == 1500
