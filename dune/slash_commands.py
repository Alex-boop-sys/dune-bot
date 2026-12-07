"""Слэш-команды модерации Дюны."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import discord
from discord import app_commands

from dune.command_parser import CommandUsageError
from dune.parsing import parse_duration


class _ChannelProxy:
    """Адаптер для приватных ответов существующих обработчиков."""

    def __init__(self, interaction: discord.Interaction) -> None:
        self.interaction = interaction
        self.id = interaction.channel_id

    async def send(self, content: str, **kwargs):
        # Внутренние ответы обработчика (например, ошибка отправки объявления)
        # направляем в ephemeral follow-up, а не в общий канал.
        kwargs.pop("reference", None)
        kwargs.pop("mention_author", None)
        return await self.interaction.followup.send(
            content[:1900],
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

def register_slash_commands(bot: discord.Client, settings, logger: logging.Logger) -> None:
    """Регистрирует команды на клиенте и синхронизирует их только с GUILD_ID."""
    tree = app_commands.CommandTree(bot)
    bot.tree = tree
    bot._slash_commands_synced = False

    async def run_moderation(
        interaction: discord.Interaction,
        *,
        action: str,
        target: discord.Member,
        reason: str = "",
        duration: str = "",
    ) -> None:
        if interaction.guild_id != settings.guild_id or interaction.guild is None:
            await interaction.response.send_message(
                "Дюна работает только на настроенном сервере.", ephemeral=True
            )
            return

        if interaction.user.id not in settings.moderator_ids:
            await interaction.response.send_message(
                "Эта команда доступна только модераторам Дюны.", ephemeral=True
            )
            return

        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message(
                "Используй команду в текстовом канале сервера.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        # Прокси позволяет вызвать существующие проверенные обработчики:
        # история, защита целей, роли, фразы и публичное уведомление остаются общими.
        proxy = SimpleNamespace(
            guild=interaction.guild,
            author=interaction.user,
            channel=_ChannelProxy(interaction),
        )

        try:
            if action in {"warn", "mute"}:
                parts = [str(target.id)]
                if action == "mute":
                    try:
                        parse_duration(duration or "10m")
                    except ValueError as error:
                        raise CommandUsageError(str(error)) from error
                    parts.append(duration or "10m")
                parts.append(str(interaction.channel_id))
                if reason.strip():
                    parts.append(reason.strip())
                await bot._command_moderation(
                    proxy, " ".join(parts), is_mute=(action == "mute")
                )
                result = (
                    f"Предупреждение для {target.mention} выдано."
                    if action == "warn"
                    else f"Мут для {target.mention} применён."
                )
            else:
                await bot._command_unmute(proxy, str(target.id), announce=False)
                result = f"Мут для {target.mention} снят."
            await interaction.followup.send(result, ephemeral=True)
        except CommandUsageError as error:
            await interaction.followup.send(str(error), ephemeral=True)
        except discord.NotFound:
            await interaction.followup.send(
                "Участник или канал не найден.", ephemeral=True
            )
        except discord.Forbidden:
            logger.warning(
                "Discord отказал в slash-команде %s от модератора %s.",
                action,
                interaction.user.id,
            )
            await interaction.followup.send(
                "У Дюны не хватает прав или роль бота находится слишком низко.",
                ephemeral=True,
            )
        except Exception:
            logger.exception(
                "Ошибка slash-команды %s от модератора %s.",
                action,
                interaction.user.id,
            )
            await interaction.followup.send(
                "Дюна споткнулся. Ошибка записана в технический журнал.",
                ephemeral=True,
            )

    @tree.command(name="варн", description="Выдать предупреждение участнику")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(участник="Кому выдать предупреждение", причина="Причина (необязательно)")
    async def warn(
        interaction: discord.Interaction,
        участник: discord.Member,
        причина: str = "",
    ) -> None:
        await run_moderation(
            interaction, action="warn", target=участник, reason=причина
        )

    @tree.command(name="мут", description="Выдать участнику тайм-аут")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(
        участник="Кого ограничить",
        длительность="Например 10m, 2h или 1d (по умолчанию 10m)",
        причина="Причина (необязательно)",
    )
    async def mute(
        interaction: discord.Interaction,
        участник: discord.Member,
        длительность: str = "10m",
        причина: str = "",
    ) -> None:
        await run_moderation(
            interaction,
            action="mute",
            target=участник,
            duration=длительность,
            reason=причина,
        )

    @tree.command(name="размут", description="Снять тайм-аут с участника")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(участник="С кого снять тайм-аут")
    async def unmute(
        interaction: discord.Interaction, участник: discord.Member
    ) -> None:
        await run_moderation(interaction, action="unmute", target=участник)

    async def sync_commands() -> None:
        if bot._slash_commands_synced:
            return
        try:
            guild = discord.Object(id=settings.guild_id)
            # Commands are copied into the server scope, not published globally.
            tree.copy_global_to(guild=guild)
            synced = await tree.sync(guild=guild)
            bot._slash_commands_synced = True
            logger.info(
                "Слэш-команды синхронизированы для GUILD_ID=%s: %d.",
                settings.guild_id,
                len(synced),
            )
        except discord.HTTPException:
            logger.exception("Не удалось синхронизировать слэш-команды Discord.")

    # discord.Client не поддерживает add_listener; DuneBot вызывает callback из on_ready.
    bot._sync_slash_commands = sync_commands
