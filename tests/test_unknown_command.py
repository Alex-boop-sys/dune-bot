"""Проверки приватных ответов на неизвестные текстовые команды."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from dune.bot import DuneBot


def test_unknown_command_is_sent_to_author_privately():
    send_dm = AsyncMock()
    send_channel = AsyncMock()
    message = SimpleNamespace(
        author=SimpleNamespace(id=111, send=send_dm),
        channel=SimpleNamespace(send=send_channel),
    )

    asyncio.run(
        DuneBot._handle_command(
            SimpleNamespace(), message, "несуществующая", ""
        )
    )

    args, kwargs = send_dm.await_args
    assert args == ("Не знаю такую команду. Напиши `Дюна помощь`.",)
    assert kwargs["allowed_mentions"].everyone is False
    send_channel.assert_not_awaited()
