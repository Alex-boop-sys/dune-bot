import discord

from dune.slash_commands import register_slash_commands


class DummySettings:
    guild_id = 123456789012345678
    moderator_ids = frozenset({111, 222})


def test_registers_only_expected_slash_commands():
    bot = discord.Client(intents=discord.Intents.none())
    register_slash_commands(bot, DummySettings(), __import__("logging").getLogger("test"))

    commands = {command.name for command in bot.tree.get_commands()}
    assert commands == {"варн", "мут", "размут"}
