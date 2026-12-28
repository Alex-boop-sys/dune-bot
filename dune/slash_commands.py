"""Приватные слэш-команды Дюны."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import discord
from discord import app_commands

from dune.command_parser import CommandUsageError
from dune.message_analysis import build_message_analysis
from dune.parsing import parse_duration


class _ChannelProxy:
    """Адаптер: ответы старых обработчиков уходят в ephemeral follow-up."""

    def __init__(self, interaction: discord.Interaction) -> None:
        self.interaction = interaction
        self.id = interaction.channel_id

    async def send(self, content: str, **kwargs):
        # Существующие обработчики используют channel.send() для ответов.
        # В slash-вызове эти ответы должны оставаться приватными.
        kwargs.pop("reference", None)
        kwargs.pop("mention_author", None)
        return await self.interaction.followup.send(
            content[:1900],
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def fetch_message(self, message_id: int) -> discord.Message:
        channel = self.interaction.channel
        if not isinstance(channel, discord.TextChannel):
            raise CommandUsageError("Используй команду в обычном текстовом канале.")
        return await channel.fetch_message(message_id)


async def _run_private(
    interaction: discord.Interaction,
    settings,
    logger: logging.Logger,
    operation: Callable[[SimpleNamespace], Awaitable[str | None]],
) -> None:
    """Проверяет доступ и запускает общий обработчик с приватным ответом."""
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
            "Используй команду в обычном текстовом канале сервера.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)

    proxy = SimpleNamespace(
        guild=interaction.guild,
        author=interaction.user,
        channel=_ChannelProxy(interaction),
        reference=None,
    )

    try:
        result = await operation(proxy)
        if result:
            await interaction.followup.send(
                result[:1900],
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
    except CommandUsageError as error:
        await interaction.followup.send(
            str(error),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.NotFound:
        await interaction.followup.send(
            "Участник, канал или сообщение не найдено.",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.Forbidden:
        logger.warning(
            "Discord отказал в slash-команде %s от модератора %s.",
            interaction.command.name if interaction.command else "unknown",
            interaction.user.id,
        )
        await interaction.followup.send(
            "У Дюны не хватает прав для этого действия. Проверь разрешения и иерархию ролей.",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except Exception:
        logger.exception(
            "Ошибка slash-команды %s от модератора %s.",
            interaction.command.name if interaction.command else "unknown",
            interaction.user.id,
        )
        await interaction.followup.send(
            "Дюна споткнулся. Ошибка записана в технический журнал.",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )


def register_slash_commands(
    bot: discord.Client, settings, logger: logging.Logger
) -> None:
    """Регистрирует приватные команды только для сервера из GUILD_ID."""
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
        async def operation(proxy: SimpleNamespace) -> str:
            parts = [str(target.id)]

            if action == "mute":
                # Используем настройку из .env, если длительность не задана явно.
                default_duration = f"{settings.mute_default_seconds // 60}m"
                selected_duration = duration.strip() or default_duration
                try:
                    parse_duration(selected_duration)
                except ValueError as error:
                    raise CommandUsageError(str(error)) from error
                parts.append(selected_duration)

            # Slash-команда публикует объявление в канале её вызова.
            parts.append(str(interaction.channel_id))
            if reason.strip():
                parts.append(reason.strip())

            if action in {"warn", "mute"}:
                await bot._command_moderation(
                    proxy, " ".join(parts), is_mute=(action == "mute")
                )
                return (
                    f"Предупреждение для {target.mention} выдано."
                    if action == "warn"
                    else f"Мут для {target.mention} применён."
                )

            await bot._command_unmute(proxy, str(target.id), announce=False)
            return f"Мут для {target.mention} снят."

        await _run_private(interaction, settings, logger, operation)

    @tree.command(name="варн", description="Выдать предупреждение участнику")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(
        участник="Кому выдать предупреждение",
        причина="Причина (необязательно)",
    )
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
        длительность="Например 10m, 2h или 1d; по умолчанию из .env",
        причина="Причина (необязательно)",
    )
    async def mute(
        interaction: discord.Interaction,
        участник: discord.Member,
        длительность: str = "",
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

    @tree.command(name="статистика", description="Показать статистику участника")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(участник="Чью статистику показать")
    async def stats(interaction: discord.Interaction, участник: discord.Member) -> None:
        async def operation(proxy: SimpleNamespace) -> None:
            await bot._command_stats(proxy, str(участник.id))

        await _run_private(interaction, settings, logger, operation)

    @tree.command(name="журнал", description="Показать последние действия Дюны")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(участник="Фильтр по участнику (необязательно)")
    async def journal(
        interaction: discord.Interaction, участник: discord.Member | None = None
    ) -> None:
        async def operation(proxy: SimpleNamespace) -> None:
            rest = str(участник.id) if участник is not None else ""
            await bot._command_journal(proxy, rest)

        await _run_private(interaction, settings, logger, operation)

    words_group = app_commands.Group(
        name="слова",
        description="Управление списком запрещённых слов и фраз",
        guild_only=True,
        default_permissions=discord.Permissions(moderate_members=True),
    )

    @words_group.command(name="добавить", description="Добавить слово или фразу")
    @app_commands.describe(слово="Слово или фраза, максимум 80 символов")
    async def words_add(interaction: discord.Interaction, слово: str) -> None:
        async def operation(proxy: SimpleNamespace) -> None:
            await bot._command_words(proxy, f"добавить {слово}")

        await _run_private(interaction, settings, logger, operation)

    @words_group.command(name="удалить", description="Убрать слово или фразу из списка")
    @app_commands.describe(слово="Точное слово или фраза из списка")
    async def words_remove(interaction: discord.Interaction, слово: str) -> None:
        async def operation(proxy: SimpleNamespace) -> None:
            await bot._command_words(proxy, f"удалить {слово}")

        await _run_private(interaction, settings, logger, operation)

    @words_group.command(name="список", description="Показать запрещённые слова")
    async def words_list(interaction: discord.Interaction) -> None:
        async def operation(proxy: SimpleNamespace) -> None:
            await bot._command_words(proxy, "список")

        await _run_private(interaction, settings, logger, operation)

    tree.add_command(words_group)

    @tree.command(
        name="удалить", description="Удалить сообщение по его ID в этом канале"
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(сообщение_id="Числовой ID сообщения")
    async def delete_message(
        interaction: discord.Interaction, сообщение_id: str
    ) -> None:
        async def operation(proxy: SimpleNamespace) -> None:
            if not сообщение_id.isdecimal():
                raise CommandUsageError("ID сообщения должен состоять только из цифр.")
            proxy.reference = SimpleNamespace(
                guild_id=interaction.guild_id,
                channel_id=interaction.channel_id,
                message_id=int(сообщение_id),
                resolved=None,
            )
            await bot._command_delete_reply(proxy)

        await _run_private(interaction, settings, logger, operation)

    @tree.command(name="сказать", description="Отправить сообщение от имени Дюны")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(
        текст="Текст сообщения от имени Дюны; упоминания не вызывают уведомлений"
    )
    async def say(
        interaction: discord.Interaction,
        текст: app_commands.Range[str, 1, 1500],
    ) -> None:
        async def operation(proxy: SimpleNamespace) -> str:
            channel = interaction.channel
            if not isinstance(channel, discord.TextChannel):
                raise CommandUsageError(
                    "Эта команда работает только в обычном текстовом канале."
                )

            message_text = текст.strip()
            if not message_text:
                raise CommandUsageError("Нельзя отправить пустое сообщение.")

            # Публикуем только текст, не раскрывая команду и личность модератора.
            # Запрещаем уведомления от @everyone, ролей и пользователей.
            sent_message = await channel.send(
                message_text,
                allowed_mentions=discord.AllowedMentions.none(),
            )

            await bot._send_audit(
                "**СООБЩЕНИЕ ОТ ДЮНЫ**\n"
                f"Модератор: <@{interaction.user.id}> (ID: {interaction.user.id})\n"
                f"Канал: <#{channel.id}>\n"
                f"Сообщение: {sent_message.jump_url}\n"
                f"Текст:\n{message_text}"
            )
            logger.info(
                "SAY: moderator=%s channel=%s message=%s text=%r",
                interaction.user.id,
                channel.id,
                sent_message.id,
                message_text,
            )
            return "Сообщение опубликовано от имени Дюны."

        await _run_private(interaction, settings, logger, operation)

    @tree.command(name="анализ", description="Показать метаданные сообщения")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(
        канал="Числовой ID канала сообщения",
        сообщение_id="Числовой ID сообщения",
    )
    async def analyze(
        interaction: discord.Interaction,
        канал: str | None = None,
        сообщение_id: str | None = None,
    ) -> None:
        # Проверка allowlist выполняется до любого обращения к целевому сообщению.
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
        if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            await interaction.response.send_message(
                "Используй команду в текстовом канале сервера.", ephemeral=True
            )
            return

        # Slash-взаимодействие Discord не содержит reply reference. Для
        # анализа выбранного сообщения используйте контекстное меню ниже.
        target_channel_id = None
        target_message_id = None
        if канал is None and сообщение_id is None:
            await interaction.response.send_message(
                "Укажи канал и ID сообщения или используй контекстное меню "
                "«Анализ сообщения» на нужном сообщении.\\n"
                "Пример: /анализ канал:123456789012345678 сообщение_id:234567890123456789",
                ephemeral=True,
            )
            return
        elif канал is not None and сообщение_id is not None:
            if not сообщение_id.isdecimal():
                await interaction.response.send_message(
                    "ID сообщения должен состоять только из цифр.\n"
                    "Использование: /анализ канал:ID сообщение_id:ID "
                    "или контекстное меню «Анализ сообщения».",
                    ephemeral=True,
                )
                return
            if not канал.isdecimal():
                await interaction.response.send_message(
                    "ID канала должен состоять только из цифр.", ephemeral=True
                )
                return
            target_channel_id = int(канал)
            target_message_id = int(сообщение_id)
        else:
            await interaction.response.send_message(
                "Укажи оба параметра — канал и ID сообщения — либо используй "
                "контекстное меню «Анализ сообщения».\n"
                "Пример: /анализ канал:123456789012345678 сообщение_id:234567890123456789",
                ephemeral=True,
            )
            return

        if target_channel_id is None or target_message_id is None:
            await interaction.response.send_message(
                "Не удалось определить сообщение. Укажи канал и ID сообщения "
                "или используй контекстное меню «Анализ сообщения».\n"
                "Пример: /анализ канал:123456789012345678 сообщение_id:234567890123456789",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            target_channel = interaction.guild.get_channel(target_channel_id)
            if target_channel is None:
                target_channel = await bot.fetch_channel(target_channel_id)
            if (
                not isinstance(target_channel, (discord.TextChannel, discord.Thread))
                or target_channel.guild.id != settings.guild_id
            ):
                raise CommandUsageError("Канал не найден на настроенном сервере.")

            target_message = await target_channel.fetch_message(target_message_id)
            webhook = None
            if target_message.webhook_id is not None:
                try:
                    # При Manage Webhooks Discord иногда раскрывает владельца webhook.
                    webhook = await bot.fetch_webhook(target_message.webhook_id)
                except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                    pass

            member = interaction.guild.get_member(target_message.author.id)
            if member is None:
                try:
                    member = await interaction.guild.fetch_member(target_message.author.id)
                except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                    pass

            report = build_message_analysis(
                target_message, interaction.guild, member=member, webhook=webhook
            )
            # Discord ограничивает одно сообщение 2000 символами. Разбиваем
            # отчёт на приватные части, не теряя длинные списки вложений/embeds.
            chunks = [
                report[index : index + 1900]
                for index in range(0, len(report), 1900)
            ]
            for chunk in chunks:
                await interaction.followup.send(
                    chunk,
                    ephemeral=True,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        except CommandUsageError as error:
            await interaction.followup.send(
                str(error), ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.NotFound:
            await interaction.followup.send(
                "Сообщение или канал не найдено. Проверь ID и доступность истории сообщений.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.Forbidden:
            await interaction.followup.send(
                "У Дюны нет доступа к этому каналу или истории сообщений.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.exception("Discord API отказал при анализе сообщения.")
            await interaction.followup.send(
                "Discord не смог предоставить данные сообщения. Попробуй ещё раз.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except Exception:
            logger.exception(
                "Ошибка /анализ от модератора %s.", interaction.user.id
            )
            await interaction.followup.send(
                "Дюна не смог завершить анализ. Ошибка записана в технический журнал.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )

    @tree.context_menu(name="Анализ сообщения")
    async def analyze_message_context(
        interaction: discord.Interaction, message: discord.Message
    ) -> None:
        # Контекстное меню — надёжный способ запустить анализ именно
        # выбранного сообщения; обычная slash-команда не получает reply reference.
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
        if message.guild is None or message.guild.id != settings.guild_id:
            await interaction.response.send_message(
                "Можно анализировать только сообщения настроенного сервера.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            webhook = None
            if message.webhook_id is not None:
                try:
                    webhook = await bot.fetch_webhook(message.webhook_id)
                except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                    pass
            member = interaction.guild.get_member(message.author.id)
            if member is None:
                try:
                    member = await interaction.guild.fetch_member(message.author.id)
                except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                    pass
            report = build_message_analysis(
                message, interaction.guild, member=member, webhook=webhook
            )
            for index in range(0, len(report), 1900):
                await interaction.followup.send(
                    report[index:index + 1900],
                    ephemeral=True,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        except discord.HTTPException:
            logger.exception("Discord API отказал при анализе сообщения из контекстного меню.")
            await interaction.followup.send(
                "Discord не смог предоставить данные сообщения. Попробуй ещё раз.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except Exception:
            logger.exception(
                "Ошибка контекстного анализа от модератора %s.", interaction.user.id
            )
            await interaction.followup.send(
                "Дюна не смог завершить анализ. Ошибка записана в технический журнал.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )

    @tree.command(name="помощь", description="Показать справку по командам Дюны")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    async def help_command(interaction: discord.Interaction) -> None:
        async def operation(proxy: SimpleNamespace) -> str:
            return (
                bot._help_text()
                + "\n\n**Slash-команды:** /варн, /мут, /размут, /статистика, "
                "/журнал, /слова добавить, /слова удалить, /слова список, "
                "/удалить, /анализ, /сказать, /помощь. Контекстное меню: "
                "«Анализ сообщения»."
            )

        await _run_private(interaction, settings, logger, operation)

    async def sync_commands() -> None:
        if bot._slash_commands_synced:
            return
        try:
            guild = discord.Object(id=settings.guild_id)
            # Копируем команды в область сервера, не публикуя их глобально.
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
