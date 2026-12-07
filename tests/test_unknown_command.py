"""Проверки того, что неизвестные текстовые команды игнорируются."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from dune.bot import DuneBot


def test_unknown_command_is_ignored():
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

    send_dm.assert_not_awaited()
    send_channel.assert_not_awaited()
