"""Discord-клиент Дюны и обработчики его текстовых команд."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import discord

from dune.command_parser import (
    CommandUsageError,
    parse_moderation_arguments,
    parse_optional_target,
)
from dune.config import Settings
from dune.database import Database
from dune.parsing import parse_dune_command
from dune.phrases import PhraseBook
from dune.slash_commands import register_slash_commands
from dune.word_filter import find_blocked_content

COMMAND_ALIASES = {
    "варн": "warn",
    "warn": "warn",
    "пред": "warn",
    "предупреждение": "warn",
    "мут": "mute",
    "mute": "mute",
    "размут": "unmute",
    "unmute": "unmute",
    "статистика": "stats",
    "стат": "stats",
    "stats": "stats",
    "журнал": "journal",
    "лог": "journal",
    "log": "journal",
    "слова": "words",
    "words": "words",
    "запрет": "words",
    "удалить": "delete",
    "удали": "delete",
    "delete": "delete",
    "помощь": "help",
    "help": "help",
}


class DuneBot(discord.Client):
    """Небольшой бот для одного сервера; команды доступны только ID из .env."""

    def __init__(
        self,
        settings: Settings,
        database: Database,
        phrases: PhraseBook,
        logger: logging.Logger,
    ) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        # Для адресного fetch_member() отдельный privileged Members Intent не нужен.
        super().__init__(intents=intents)

        self.settings = settings
        self.database = database
        self.phrases = phrases
        self.logger = logger
        self._startup_logged = False
        register_slash_commands(self, settings, logger)

    async def on_ready(self) -> None:
        await self._sync_slash_commands()

        guild = self.get_guild(self.settings.guild_id)
        if guild is None:
            self.logger.error(
                "Бот подключён, но сервер GUILD_ID=%s не найден. Проверь GUILD_ID и приглашение бота.",
                self.settings.guild_id,
            )
            return

        try:
            bot_member = await self._resolve_bot_member(guild)
        except (discord.Forbidden, discord.HTTPException):
            bot_member = None
            self.logger.exception(
                "Не удалось получить сведения о роли Дюны на сервере."
            )

        if bot_member is not None:
            permissions = bot_member.guild_permissions
            if not permissions.manage_messages:
                self.logger.warning("У Дюны нет серверного разрешения Manage Messages.")
            if not permissions.moderate_members:
                self.logger.warning(
                    "У Дюны нет серверного разрешения Moderate Members."
                )

            # Права могут отличаться в отдельных каналах из-за permission overwrites.
            for channel in guild.text_channels:
                channel_permissions = channel.permissions_for(bot_member)
                if not channel_permissions.view_channel:
                    self.logger.warning(
                        "Дюна не видит канал #%s (%s).", channel.name, channel.id
                    )
                    continue
                if not channel_permissions.read_message_history:
                    self.logger.warning(
                        "В канале #%s нет Read Message History.", channel.name
                    )
                if not channel_permissions.manage_messages:
                    self.logger.warning(
                        "В канале #%s нет Manage Messages — фильтр не сможет удалять сообщения.",
                        channel.name,
                    )

            for channel_id, purpose in (
                (self.settings.default_channel_id, "DEFAULT_CHANNEL_ID"),
                (self.settings.log_channel_id, "LOG_CHANNEL_ID"),
            ):
                try:
                    output_channel = await self._resolve_text_channel(guild, channel_id)
                    output_permissions = output_channel.permissions_for(bot_member)
                    if not output_permissions.send_messages:
                        self.logger.warning("В %s у Дюны нет Send Messages.", purpose)
                    if purpose == "LOG_CHANNEL_ID":
                        everyone_permissions = output_channel.permissions_for(
                            guild.default_role
                        )
                        if everyone_permissions.view_channel:
                            self.logger.warning(
                                "LOG_CHANNEL_ID доступен роли @everyone. Закрой канал от обычных участников."
                            )
                except (CommandUsageError, discord.Forbidden, discord.HTTPException):
                    self.logger.exception(
                        "Не удалось проверить %s=%s.", purpose, channel_id
                    )

        self.logger.info(
            "Подключён как %s (%s). Сервер: %s (%s).",
            self.user,
            self.user.id,
            guild.name,
            guild.id,
        )
        if not self._startup_logged:
            self.logger.info(
                "Модераторов в allowlist: %d. Мут по умолчанию: %d секунд.",
                len(self.settings.moderator_ids),
                self.settings.mute_default_seconds,
            )
            await self._send_audit(
                f"**Дюна запущен**\nСервер: {guild.name}\nМодераторов в списке: {len(self.settings.moderator_ids)}"
            )
            self._startup_logged = True

    async def on_message(self, message: discord.Message) -> None:
        try:
            if not self._is_target_guild_message(message):
                return

            parsed_command = parse_dune_command(message.content)
            if message.author.id in self.settings.moderator_ids:
                # Команды доступны строго ID из MODERATOR_IDS.
                if parsed_command is not None:
                    await self._handle_command(message, *parsed_command)
                return

            if self._is_exempt_author(message):
                return

            await self._check_and_delete(message)
        except Exception:
            self.logger.exception(
                "Необработанная ошибка при обработке сообщения %s.", message.id
            )

    async def on_message_edit(
        self, before: discord.Message, after: discord.Message
    ) -> None:
        try:
            # Проверяем и изменения вложений, даже если текст не изменился.
            if not self._is_target_guild_message(after):
                return
            if self._is_exempt_author(after):
                return
            await self._check_and_delete(after)
        except Exception:
            self.logger.exception(
                "Необработанная ошибка при обработке изменения сообщения %s.", after.id
            )

    def _is_target_guild_message(self, message: discord.Message) -> bool:
        return (
            message.guild is not None
            and message.guild.id == self.settings.guild_id
            and not message.author.bot
            and message.webhook_id is None
        )

    def _is_exempt_author(self, message: discord.Message) -> bool:
        """Не фильтруем сообщения модераторов, перечисленных в MODERATOR_IDS."""
        return message.author.id in self.settings.moderator_ids

    async def _handle_command(
        self, message: discord.Message, command_text: str, rest: str
    ) -> None:
        command = COMMAND_ALIASES.get(command_text)
        if command is None:
            try:
                await message.author.send(
                    "Не знаю такую команду. Напиши `Дюна помощь`.",
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.Forbidden:
                self.logger.warning(
                    "Не удалось отправить личную подсказку модератору %s: личные сообщения закрыты.",
                    message.author.id,
                )
            except discord.HTTPException:
                self.logger.exception(
                    "Не удалось отправить личную подсказку модератору %s.",
                    message.author.id,
                )
            return

        try:
            if command == "help":
                await self._reply(message, self._help_text())
            elif command in {"warn", "mute"}:
                await self._command_moderation(
                    message, rest, is_mute=(command == "mute")
                )
            elif command == "unmute":
                await self._command_unmute(message, rest)
            elif command == "stats":
                await self._command_stats(message, rest)
            elif command == "journal":
                await self._command_journal(message, rest)
            elif command == "words":
                await self._command_words(message, rest)
            elif command == "delete":
                await self._command_delete_reply(message)
        except CommandUsageError as error:
            await self._reply(
                message, f"{error}\nНапиши `Дюна помощь`, чтобы посмотреть примеры."
            )
        except discord.NotFound:
            await self._reply(
                message, "Не нашёл указанного участника или канала. Проверь ID."
            )
        except discord.Forbidden:
            self.logger.warning(
                "Discord отказал в выполнении команды от модератора %s.",
                message.author.id,
            )
            await self._reply(
                message,
                "У Дюны не хватает прав для этого действия. Проверь разрешения и иерархию ролей.",
            )
        except Exception:
            self.logger.exception(
                "Ошибка команды %r от модератора %s.", command_text, message.author.id
            )
            await self._reply(
                message, "Ой. Дюна споткнулся. Ошибка записана в технический журнал."
            )

    async def _command_moderation(
        self, message: discord.Message, rest: str, *, is_mute: bool
    ) -> None:
        guild = message.guild
        assert guild is not None

        known_channel_ids = {channel.id for channel in guild.text_channels}
        args = parse_moderation_arguments(
            rest, is_mute=is_mute, known_channel_ids=known_channel_ids
        )
        target = await self._resolve_member(guild, args.target_id)
        self._ensure_safe_target(guild, target, message.author.id)

        reason = args.reason.strip() or "Не указана"
        destination_id = args.channel_id or self.settings.default_channel_id
        destination = await self._resolve_text_channel(guild, destination_id)

        if not is_mute:
            template = self.phrases.choose("warn")
            outgoing = self.phrases.render(template, user=target.mention, reason=reason)
            if args.reason and not self.phrases.uses_field(template, "reason"):
                outgoing += f"\nПричина: {args.reason}"

            await destination.send(
                outgoing,
                allowed_mentions=discord.AllowedMentions(
                    users=[target], roles=False, everyone=False, replied_user=False
                ),
            )
            self.database.add_action(
                "warn",
                target_id=target.id,
                moderator_id=message.author.id,
                channel_id=destination.id,
                reason=reason,
            )
            self.logger.info(
                "WARN: target=%s moderator=%s channel=%s reason=%r",
                target.id,
                message.author.id,
                destination.id,
                reason,
            )
            await self._send_audit(
                f"**WARN** | нарушитель: <@{target.id}> | модератор: <@{message.author.id}>\n"
                f"Канал: <#{destination.id}>\nПричина: {reason}"
            )
            return

        duration_seconds = args.duration_seconds or self.settings.mute_default_seconds
        bot_member = await self._resolve_bot_member(guild)
        if not bot_member.guild_permissions.moderate_members:
            raise CommandUsageError("У Дюны нет разрешения Moderate Members.")
        if target.top_role >= bot_member.top_role:
            raise CommandUsageError("Роль Дюны должна находиться выше роли нарушителя.")

        await target.timeout(
            timedelta(seconds=duration_seconds),
            reason=self._audit_reason(message.author.id, reason),
        )
        duration_label = self._format_duration(duration_seconds)
        self.database.add_action(
            "mute",
            target_id=target.id,
            moderator_id=message.author.id,
            channel_id=destination.id,
            reason=reason,
            duration_seconds=duration_seconds,
        )
        self.logger.info(
            "MUTE: target=%s moderator=%s duration=%s channel=%s reason=%r",
            target.id,
            message.author.id,
            duration_seconds,
            destination.id,
            reason,
        )

        template = self.phrases.choose("mute")
        outgoing = self.phrases.render(
            template, user=target.mention, duration=duration_label, reason=reason
        )
        if args.reason and not self.phrases.uses_field(template, "reason"):
            outgoing += f"\nПричина: {args.reason}"
        try:
            await destination.send(
                outgoing,
                allowed_mentions=discord.AllowedMentions(
                    users=[target], roles=False, everyone=False, replied_user=False
                ),
            )
        except (discord.Forbidden, discord.HTTPException):
            self.logger.exception(
                "Мут применён, но сообщение не удалось отправить в канал %s.",
                destination.id,
            )
            await self._reply(
                message,
                f"Мут на {duration_label} применён, но Дюна не смог написать в канал <#{destination.id}>.",
            )

        await self._send_audit(
            f"**MUTE** | нарушитель: <@{target.id}> | модератор: <@{message.author.id}>\n"
            f"Срок: {duration_label} | канал уведомления: <#{destination.id}>\nПричина: {reason}"
        )

    async def _command_unmute(
        self, message: discord.Message, rest: str, *, announce: bool = True
    ) -> None:
        target_id = self._require_single_target(rest)
        guild = message.guild
        assert guild is not None
        target = await self._resolve_member(guild, target_id)
        self._ensure_safe_target(guild, target, message.author.id)

        bot_member = await self._resolve_bot_member(guild)
        if not bot_member.guild_permissions.moderate_members:
            raise CommandUsageError("У Дюны нет разрешения Moderate Members.")
        if target.top_role >= bot_member.top_role:
            raise CommandUsageError("Роль Дюны должна находиться выше роли участника.")
        if target.timed_out_until is None or target.timed_out_until <= datetime.now(
            timezone.utc
        ):
            raise CommandUsageError("У этого участника сейчас нет активного мута.")

        await target.timeout(
            None, reason=self._audit_reason(message.author.id, "Мут снят модератором")
        )
        self.database.add_action(
            "unmute",
            target_id=target.id,
            moderator_id=message.author.id,
            channel_id=message.channel.id,
            reason="Мут снят модератором",
        )
        if announce:
            await self._reply(
                message, f"{target.mention}, Дюна снял с тебя мут. Веди себя прилично!"
            )
        await self._send_audit(
            f"**UNMUTE** | участник: <@{target.id}> | модератор: <@{message.author.id}>"
        )
        self.logger.info("UNMUTE: target=%s moderator=%s", target.id, message.author.id)

    async def _command_stats(self, message: discord.Message, rest: str) -> None:
        target_id = self._require_single_target(rest)
        stats = self.database.get_stats(target_id)
        lines = [
            f"**Статистика <@{target_id}>**",
            f"Предупреждений: **{stats['warns']}**",
            f"Мутов: **{stats['mutes']}**",
            f"Автоматически удалённых сообщений: **{stats['auto_deletes']}**",
        ]
        guild = message.guild
        if guild is not None:
            member = guild.get_member(target_id)
            if member is not None and member.timed_out_until is not None:
                until = member.timed_out_until
                if until > datetime.now(timezone.utc):
                    lines.append(
                        f"Текущий мут действует до: {until:%d.%m.%Y %H:%M} UTC"
                    )
        await self._reply(message, "\n".join(lines))

    async def _command_journal(self, message: discord.Message, rest: str) -> None:
        target_id = parse_optional_target(rest)
        rows = self.database.get_actions(target_id=target_id, limit=10)
        title = (
            f"Журнал действий для <@{target_id}>"
            if target_id
            else "Последние действия Дюны"
        )
        if not rows:
            await self._reply(message, f"**{title}**\nЗаписей пока нет.")
            return

        action_names = {
            "warn": "WARN",
            "mute": "MUTE",
            "unmute": "UNMUTE",
            "auto_delete": "АВТОУДАЛЕНИЕ",
            "manual_delete": "УДАЛЕНИЕ",
            "word_add": "ДОБАВЛЕНИЕ СЛОВА",
            "word_remove": "УДАЛЕНИЕ СЛОВА",
        }
        lines = [f"**{title} (последние {len(rows)})**"]
        for row in rows:
            timestamp = datetime.fromisoformat(row["created_at"]).astimezone(
                timezone.utc
            )
            action_name = action_names.get(
                row["action_type"], row["action_type"].upper()
            )
            status = "" if row["status"] == "success" else f" [{row['status']}]"
            parts = [f"{timestamp:%d.%m.%Y %H:%M} UTC — **{action_name}**{status}"]
            if row["target_id"]:
                parts.append(f"участник <@{row['target_id']}>")
            if row["moderator_id"]:
                parts.append(f"модератор <@{row['moderator_id']}>")
            if row["duration_seconds"]:
                parts.append(f"срок {self._format_duration(row['duration_seconds'])}")
            if row["matched_word"]:
                parts.append(f"слово: `{row['matched_word']}`")
            elif row["reason"] and row["action_type"] not in {
                "word_add",
                "word_remove",
            }:
                parts.append(f"причина: {self._shorten(row['reason'], 90)}")
            lines.append("• " + "; ".join(parts))

        await self._reply(message, "\n".join(lines)[:1900])

    async def _command_words(self, message: discord.Message, rest: str) -> None:
        parts = rest.split(maxsplit=1)
        subcommand = parts[0].casefold() if parts else ""
        value = parts[1].strip() if len(parts) > 1 else ""

        if subcommand in {"добавить", "add"}:
            if not value:
                raise CommandUsageError(
                    "Укажи слово или фразу: `Дюна слова добавить слово`."
                )
            if len(value) > 80:
                raise CommandUsageError(
                    "Слово или фраза не должны быть длиннее 80 символов."
                )
            added = self.database.add_blocked_word(value, message.author.id)
            if not added:
                await self._reply(message, "Это слово уже есть в списке.")
                return
            self.database.add_action(
                "word_add",
                moderator_id=message.author.id,
                channel_id=message.channel.id,
                reason=f"Добавлено правило: {value}",
                matched_word=value,
            )
            await self._reply(message, f"Добавил в список: `{value}`.")
            await self._send_audit(
                f"**СЛОВО ДОБАВЛЕНО** | `{value}` | модератор: <@{message.author.id}>"
            )
            self.logger.info(
                "BLOCKED WORD ADDED: moderator=%s word=%r", message.author.id, value
            )
            return

        if subcommand in {"удалить", "remove", "убрать"}:
            if not value:
                raise CommandUsageError(
                    "Укажи точное слово или фразу, которую нужно удалить."
                )
            removed = self.database.remove_blocked_word(value)
            if removed is None:
                await self._reply(message, "Такого слова в списке нет.")
                return
            self.database.add_action(
                "word_remove",
                moderator_id=message.author.id,
                channel_id=message.channel.id,
                reason=f"Удалено правило: {removed}",
                matched_word=removed,
            )
            await self._reply(message, f"Убрал из списка: `{removed}`.")
            await self._send_audit(
                f"**СЛОВО УДАЛЕНО** | `{removed}` | модератор: <@{message.author.id}>"
            )
            self.logger.info(
                "BLOCKED WORD REMOVED: moderator=%s word=%r", message.author.id, removed
            )
            return

        if subcommand in {"список", "list"} and not value:
            words = self.database.get_blocked_words()
            if not words:
                await self._reply(message, "Список запрещённых слов пока пуст.")
                return
            shown = words[:50]
            body = "\n".join(f"• `{word}`" for word in shown)
            if len(words) > len(shown):
                body += f"\n… и ещё {len(words) - len(shown)}."
            await self._reply(
                message, f"**Запрещённые слова ({len(words)}):**\n{body}"[:1900]
            )
            return

        raise CommandUsageError(
            "Команды списка: `Дюна слова добавить слово`, `Дюна слова удалить слово`, `Дюна слова список`."
        )

    async def _command_delete_reply(self, message: discord.Message) -> None:
        reference = message.reference
        if reference is None or reference.message_id is None:
            raise CommandUsageError(
                "Чтобы удалить сообщение, ответь на него командой `Дюна удалить`."
            )
        if (
            reference.guild_id != self.settings.guild_id
            or reference.channel_id != message.channel.id
        ):
            raise CommandUsageError(
                "Можно удалять только сообщение из этого же сервера и канала."
            )

        target_message: discord.Message | None = None
        if isinstance(reference.resolved, discord.Message):
            target_message = reference.resolved
        if target_message is None:
            target_message = await message.channel.fetch_message(reference.message_id)

        target_author_permissions = getattr(
            target_message.author, "guild_permissions", None
        )
        if (
            target_message.author.bot
            or target_message.author.id in self.settings.moderator_ids
            or target_message.author.id == message.guild.owner_id
            or bool(
                target_author_permissions and target_author_permissions.administrator
            )
        ):
            raise CommandUsageError(
                "Дюна удаляет этим способом только сообщения обычных участников."
            )

        try:
            await target_message.delete()
        except discord.NotFound:
            await self._reply(message, "Это сообщение уже удалено.")
            return

        self.database.add_action(
            "manual_delete",
            target_id=target_message.author.id,
            moderator_id=message.author.id,
            channel_id=message.channel.id,
            message_id=target_message.id,
            reason="Ручное удаление модератором",
        )
        await self._reply(message, "Готово! Дюна убрал сообщение.")
        await self._send_audit(
            f"**РУЧНОЕ УДАЛЕНИЕ** | автор: <@{target_message.author.id}> | "
            f"модератор: <@{message.author.id}> | канал: <#{message.channel.id}> | сообщение: `{target_message.id}`"
        )
        self.logger.info(
            "MANUAL DELETE: message=%s author=%s moderator=%s channel=%s",
            target_message.id,
            target_message.author.id,
            message.author.id,
            message.channel.id,
        )

    async def _check_and_delete(self, message: discord.Message) -> None:
        """Проверяет текст, имена вложений и ссылки, затем удаляет сообщение."""

        words = self.database.get_blocked_words()

        if not words:
            return

        # Собираем имена прикреплённых файлов.
        attachment_names = [
            attachment.filename
            for attachment in message.attachments
            if attachment.filename
        ]

        # Здесь будут ссылки на медиа из Discord Embed.
        media_urls: list[str] = []

        for embed in message.embeds:
            # Основная ссылка, изображение, миниатюра, видео и источник.
            urls = (
                getattr(embed, "url", None),
                getattr(getattr(embed, "image", None), "url", None),
                getattr(getattr(embed, "thumbnail", None), "url", None),
                getattr(getattr(embed, "video", None), "url", None),
                getattr(getattr(embed, "author", None), "url", None),
                getattr(getattr(embed, "provider", None), "url", None),
            )

            media_urls.extend(str(url) for url in urls if url)

        # Проверяем все источники одним механизмом.
        match = find_blocked_content(
            message.content,
            words,
            attachment_names=attachment_names,
            media_urls=media_urls,
        )

        if match is None:
            return

        matched_word, match_source = match

        try:
            await message.delete()

        except discord.NotFound:
            # Сообщение удалили раньше — это нормальная ситуация.
            self.logger.info(
                "Сообщение %s уже удалено до обработки Дюной.",
                message.id,
            )
            return

        except discord.Forbidden:
            self.logger.error(
                "Нет Manage Messages для сообщения %s в канале %s.",
                message.id,
                message.channel.id,
            )

            self.database.add_action(
                "auto_delete",
                target_id=message.author.id,
                channel_id=message.channel.id,
                message_id=message.id,
                matched_word=matched_word,
                status="failed",
                reason=f"Missing Permissions; совпадение в {match_source}",
            )

            await self._send_audit(
                f"**НЕ УДАЛОСЬ УДАЛИТЬ** | участник: <@{message.author.id}> | "
                f"канал: <#{message.channel.id}> | "
                f"совпадение: `{matched_word}` | источник: {match_source}"
            )
            return

        except discord.HTTPException as error:
            self.logger.exception(
                "Discord API не удалил сообщение %s: %s",
                message.id,
                error,
            )

            self.database.add_action(
                "auto_delete",
                target_id=message.author.id,
                channel_id=message.channel.id,
                message_id=message.id,
                matched_word=matched_word,
                status="failed",
                reason=f"{str(error)[:240]}; совпадение в {match_source}",
            )
            return

        # Сообщение успешно удалено — записываем событие.
        self.database.add_action(
            "auto_delete",
            target_id=message.author.id,
            channel_id=message.channel.id,
            message_id=message.id,
            matched_word=matched_word,
            reason=f"Совпадение в {match_source}",
        )

        self.logger.info(
            "AUTO DELETE: message=%s author=%s channel=%s matched=%r source=%s",
            message.id,
            message.author.id,
            message.channel.id,
            matched_word,
            match_source,
        )

        await self._send_audit(
            f"**АВТОУДАЛЕНИЕ** | участник: <@{message.author.id}> | "
            f"канал: <#{message.channel.id}> | "
            f"совпадение: `{matched_word}` | источник: {match_source} | "
            f"сообщение: `{message.id}`"
        )

    async def _resolve_bot_member(self, guild: discord.Guild) -> discord.Member:
        """Возвращает объект роли самого бота, при необходимости получая его через REST."""
        bot_member = guild.me
        if bot_member is not None:
            return bot_member
        if self.user is None:
            raise CommandUsageError(
                "Дюна ещё не получил собственный профиль от Discord."
            )
        return await guild.fetch_member(self.user.id)

    async def _resolve_member(
        self, guild: discord.Guild, member_id: int
    ) -> discord.Member:
        member = guild.get_member(member_id)
        if member is not None:
            return member
        try:
            return await guild.fetch_member(member_id)
        except discord.NotFound as error:
            raise CommandUsageError(
                "Участник с таким ID не найден на сервере."
            ) from error

    def _ensure_safe_target(
        self, guild: discord.Guild, target: discord.Member, moderator_id: int
    ) -> None:
        if target.bot:
            raise CommandUsageError("Дюна не применяет наказания к ботам.")
        if target.id == moderator_id:
            raise CommandUsageError("Нельзя применить эту команду к самому себе.")
        if target.id == guild.owner_id or target.id in self.settings.moderator_ids:
            raise CommandUsageError(
                "Дюна не применяет наказания к владельцу сервера и модераторам из .env."
            )
        if target.guild_permissions.administrator:
            raise CommandUsageError(
                "Дюна не применяет наказания к участникам с Administrator."
            )

    async def _resolve_text_channel(
        self, guild: discord.Guild, channel_id: int
    ) -> discord.TextChannel:
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(channel_id)
            except discord.NotFound as error:
                raise CommandUsageError("Канал не найден.") from error
        if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id:
            raise CommandUsageError("Укажи текстовый канал этого сервера.")
        return channel

    async def _reply(self, message: discord.Message, content: str) -> None:
        await message.channel.send(
            content[:1900],
            allowed_mentions=discord.AllowedMentions.none(),
            reference=message,
            mention_author=False,
        )

    async def _send_audit(self, content: str) -> None:
        try:
            guild = self.get_guild(self.settings.guild_id)
            if guild is None:
                self.logger.error(
                    "Сервер недоступен; запись в Discord-журнал пропущена."
                )
                return
            channel = await self._resolve_text_channel(
                guild, self.settings.log_channel_id
            )
            # Не отправляем сведения о модерации в канал, который виден @everyone.
            if channel.permissions_for(guild.default_role).view_channel:
                self.logger.error(
                    "LOG_CHANNEL_ID=%s доступен @everyone. Запись в Discord-журнал пропущена.",
                    self.settings.log_channel_id,
                )
                return
            await channel.send(
                content[:1900], allowed_mentions=discord.AllowedMentions.none()
            )
        except (
            CommandUsageError,
            discord.Forbidden,
            discord.NotFound,
            discord.HTTPException,
        ):
            self.logger.exception(
                "Не удалось отправить запись в закрытый журнал Discord."
            )

    def _require_single_target(self, rest: str) -> int:
        try:
            target_id = parse_optional_target(rest)
        except CommandUsageError:
            raise
        if target_id is None:
            raise CommandUsageError("Укажи участника упоминанием или числовым ID.")
        return target_id

    @staticmethod
    def _audit_reason(moderator_id: int, reason: str) -> str:
        return f"Dune | moderator={moderator_id} | {reason}"[:480]

    @staticmethod
    def _shorten(value: str, limit: int) -> str:
        value = " ".join(value.split())
        return value if len(value) <= limit else value[: limit - 1] + "…"

    @staticmethod
    def _format_duration(seconds: int) -> str:
        """Форматирует срок естественно для русской фразы персонажа."""
        if seconds % (7 * 86400) == 0:
            amount = seconds // (7 * 86400)
            forms = ("неделя", "недели", "недель")
        elif seconds % 86400 == 0:
            amount = seconds // 86400
            forms = ("день", "дня", "дней")
        elif seconds % 3600 == 0:
            amount = seconds // 3600
            forms = ("час", "часа", "часов")
        else:
            amount = seconds // 60
            forms = ("минута", "минуты", "минут")

        last_two = amount % 100
        last = amount % 10
        if 11 <= last_two <= 14:
            unit = forms[2]
        elif last == 1:
            unit = forms[0]
        elif 2 <= last <= 4:
            unit = forms[1]
        else:
            unit = forms[2]
        return f"{amount} {unit}"

    @staticmethod
    def _help_text() -> str:
        return (
            "**Команды Дюны**\n"
            "`Дюна варн/пред @участник [#канал или ID канала] [причина]`\n"
            "`Дюна мут @участник [10m/2h/1d] [#канал/ID] [причина]`\n"
            "`Дюна размут @участник`\n"
            "`Дюна статистика @участник`\n"
            "`Дюна журнал [@участник]`\n"
            "`Дюна слова/запрет добавить [слово или фразу]`\n"
            "`Дюна слова удалить [слово или фразу]`\n"
            "`Дюна слова список`\n"
            "`Дюна помощь` — эта справка.\n\n"
            "Если канал не указан, уведомление отправляется в #общий-чат.\n"
            "Без длительности мут по умолчанию составляет 10 минут."
        )
