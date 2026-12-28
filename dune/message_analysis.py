"""Формирование подробного отчёта о сообщении Discord."""

from __future__ import annotations

from datetime import timezone
from typing import Any

import discord


def _value(value: Any, limit: int = 300) -> str:
    if value is None:
        return "—"
    text = str(value).replace("`", "ˋ").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _timestamp(value: Any) -> str:
    if value is None:
        return "—"
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _flag_names(flags: Any) -> str:
    if flags is None:
        return "—"
    names = [name for name, enabled in flags if enabled]
    return ", ".join(names) if names else "нет"


def build_message_analysis(
    message: discord.Message,
    guild: discord.Guild,
    *,
    member: discord.Member | None = None,
    webhook: discord.Webhook | None = None,
) -> str:
    """Возвращает доступные боту метаданные сообщения, автора и источника."""
    author = message.author
    lines = [
        "**АНАЛИЗ СООБЩЕНИЯ**",
        f"Сервер: {_value(guild.name)} (ID: `{guild.id}`)",
        f"Канал: #{_value(getattr(message.channel, 'name', 'unknown'))} "
        f"(ID: `{message.channel.id}`, тип: {_value(message.channel.type)})",
        f"Сообщение: `{message.id}`",
        f"Ссылка: {message.jump_url}",
        f"Создано: {_timestamp(message.created_at)}",
        f"Изменено: {_timestamp(message.edited_at)}",
        f"Тип сообщения: {_value(message.type.name)} ({message.type.value})",
        f"Закреплено: {'да' if message.pinned else 'нет'} | TTS: {'да' if message.tts else 'нет'}",
        f"Флаги сообщения: `{getattr(message.flags, 'value', 0)}`",
        f"Nonce: `{_value(getattr(message, 'nonce', None))}`",
        "",
        "**АВТОР**",
        f"Отображаемое имя: {_value(getattr(author, 'display_name', author.name))}",
        f"Имя аккаунта: {_value(author.name)}",
        f"Глобальное имя: {_value(getattr(author, 'global_name', None))}",
        f"ID автора: `{author.id}`",
        f"Это бот: {'да' if author.bot else 'нет'} | Системный аккаунт: {'да' if author.system else 'нет'}",
        f"Аккаунт создан: {_timestamp(author.created_at)}",
        f"Публичные флаги аккаунта: {_value(getattr(getattr(author, 'public_flags', None), 'value', None))}",
        f"Аватар: {getattr(getattr(author, 'display_avatar', None), 'url', '—')}",
    ]

    if member is not None:
        lines.extend(
            [
                "",
                "**УЧАСТИЕ НА СЕРВЕРЕ**",
                f"Ник на сервере: {_value(member.nick)}",
                f"Присоединился: {_timestamp(member.joined_at)}",
                f"Буст с: {_timestamp(member.premium_since)}",
                f"В тайм-ауте до: {_timestamp(member.timed_out_until)}",
                f"Ожидает прохождения экрана правил: {'да' if member.pending else 'нет'}",
                f"Высшая роль: {_value(member.top_role.name)} (ID: `{member.top_role.id}`)",
                "Роли: "
                + (
                    ", ".join(
                        f"{_value(role.name, 80)} (`{role.id}`)"
                        for role in member.roles[1:]
                    )
                    or "нет"
                ),
                f"Права администратора: {'да' if member.guild_permissions.administrator else 'нет'}",
                f"Права модерации участников: {'да' if member.guild_permissions.moderate_members else 'нет'}",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "**УЧАСТИЕ НА СЕРВЕРЕ**",
                "Участник не найден в кэше и через API (возможно, уже покинул сервер).",
            ]
        )

    lines.extend(
        [
            "",
            "**ИСТОЧНИК / ПРИЛОЖЕНИЕ**",
            f"Webhook ID: `{message.webhook_id or '—'}`",
            f"Application ID: `{getattr(message, 'application_id', None) or '—'}`",
        ]
    )
    if webhook is not None:
        owner = getattr(webhook, "user", None)
        lines.extend(
            [
                f"Webhook имя: {_value(webhook.name)}",
                f"Webhook тип: {_value(webhook.type)}",
                f"Webhook владелец: {_value(owner)} (ID: `{getattr(owner, 'id', '—')}`)",
                f"Webhook application ID: `{getattr(webhook, 'application_id', None) or '—'}`",
            ]
        )
    elif message.webhook_id is not None:
        lines.append(
            "Данные webhook: Discord не разрешил получить дополнительные сведения."
        )

    metadata = getattr(message, "interaction_metadata", None)
    if metadata is not None:
        metadata_user = getattr(metadata, "user", None)
        lines.extend(
            [
                f"Вызвано взаимодействием: да",
                f"Interaction ID: `{getattr(metadata, 'id', None) or '—'}`",
                f"Тип interaction: `{_value(getattr(metadata, 'type', None))}`",
                f"Пользователь взаимодействия: {_value(metadata_user)} "
                f"(ID: `{getattr(metadata_user, 'id', '—')}`)",
                f"ID исходного сообщения взаимодействия: `{getattr(metadata, 'original_response_message_id', None) or '—'}`",
                f"ID сообщения, с которого запущено взаимодействие: `{getattr(metadata, 'interacted_message_id', None) or '—'}`",
            ]
        )
        owners = getattr(metadata, "authorizing_integration_owners", None)
        if owners:
            lines.append(f"Владельцы интеграции: `{_value(owners, 500)}`")
        triggering = getattr(metadata, "triggering_interaction_metadata", None)
        if triggering is not None:
            triggering_user = getattr(triggering, "user", None)
            lines.append(
                f"Предыдущее interaction: ID `{getattr(triggering, 'id', '—')}`, "
                f"пользователь {_value(triggering_user)} "
                f"(ID: `{getattr(triggering_user, 'id', '—')}`)"
            )
    else:
        lines.append("Вызвано взаимодействием: нет данных")

    reference = message.reference
    if reference is not None:
        lines.extend(
            [
                "",
                "**ССЫЛКА НА ДРУГОЕ СООБЩЕНИЕ**",
                f"Referenced message ID: `{reference.message_id or '—'}`",
                f"Referenced channel ID: `{reference.channel_id or '—'}`",
                f"Referenced guild ID: `{reference.guild_id or '—'}`",
                f"Тип ссылки: {_value(reference.type)}",
            ]
        )

    lines.extend(["", "**СОДЕРЖИМОЕ**"])
    content = message.content or "(пусто или недоступно через API)"
    content = content.replace("```", "` ` `")
    if len(content) > 1200:
        content = content[:1200] + "… [текст сокращён]"
    lines.append(f"```\n{content}\n```")

    lines.extend(["", f"**УПОМИНАНИЯ**"])
    lines.append(
        "Пользователи: "
        + (", ".join(f"{user} (`{user.id}`)" for user in message.mentions) or "нет")
    )
    lines.append(
        "Роли: "
        + (
            ", ".join(f"{role.name} (`{role.id}`)" for role in message.role_mentions)
            or "нет"
        )
    )
    lines.append(
        f"Упоминание @everyone/@here: {'да' if message.mention_everyone else 'нет'}"
    )

    lines.extend(["", f"**ВЛОЖЕНИЯ ({len(message.attachments)})**"])
    for attachment in message.attachments:
        lines.extend(
            [
                f"• {_value(attachment.filename)} | ID: `{attachment.id}` | "
                f"размер: {attachment.size} байт | тип: {_value(attachment.content_type)}",
                f"  URL: {attachment.url}",
            ]
        )

    lines.extend(["", f"**EMBEDS ({len(message.embeds)})**"])
    for index, embed in enumerate(message.embeds, start=1):
        lines.append(
            f"{index}. тип: {_value(embed.type)} | заголовок: {_value(embed.title)} | "
            f"описание: {_value(embed.description, 250)} | URL: {_value(embed.url)}"
        )
        if embed.author and embed.author.name:
            lines.append(f"   Автор embed: {_value(embed.author.name)}")
        if embed.provider and embed.provider.name:
            lines.append(f"   Провайдер: {_value(embed.provider.name)}")
        if embed.image and embed.image.url:
            lines.append(f"   Изображение: {embed.image.url}")
        if embed.thumbnail and embed.thumbnail.url:
            lines.append(f"   Миниатюра: {embed.thumbnail.url}")
        if embed.fields:
            for field in embed.fields[:10]:
                lines.append(
                    f"   Поле: {_value(field.name, 80)} = {_value(field.value, 180)}"
                )

    lines.extend(
        [
            "",
            "**ДОПОЛНИТЕЛЬНО**",
            f"Количество стикеров: {len(message.stickers)}",
            f"Количество компонентов: {len(message.components)}",
            f"Количество реакций: {len(message.reactions)}",
        ]
    )
    for reaction in message.reactions[:20]:
        lines.append(f"• {_value(reaction.emoji)} — {reaction.count}")

    lines.extend(
        [
            "",
            "__________",
        ]
    )
    return "\n".join(lines)
