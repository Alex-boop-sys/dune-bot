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
    }

    words_group = commands["слова"]
    words_subcommands = {command.name for command in words_group.commands}
    assert words_subcommands == {"добавить", "удалить", "список"}
    assert words_group.guild_only is True
    assert words_group.default_permissions.moderate_members is True

    say_command = commands["сказать"]
    assert say_command.guild_only is True
    assert say_command.default_permissions.moderate_members is True
    assert say_command.parameters[0].max_length == 1500
