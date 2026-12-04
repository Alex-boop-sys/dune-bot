"""Хранение журнала модерации и запрещённых слов в SQLite."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dune.parsing import normalize_text


class Database:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=5.0)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA busy_timeout = 5000")
        self._create_tables()

    def _create_tables(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS moderation_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action_type TEXT NOT NULL,
                target_id INTEGER,
                moderator_id INTEGER,
                channel_id INTEGER,
                reason TEXT,
                duration_seconds INTEGER,
                message_id INTEGER,
                matched_word TEXT,
                status TEXT NOT NULL DEFAULT 'success',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_actions_target
                ON moderation_actions(target_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_actions_type_status
                ON moderation_actions(action_type, status);
            CREATE INDEX IF NOT EXISTS idx_actions_created
                ON moderation_actions(created_at DESC);

            CREATE TABLE IF NOT EXISTS blocked_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL,
                word_norm TEXT NOT NULL UNIQUE,
                added_by INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        self.connection.commit()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def add_action(
        self,
        action_type: str,
        *,
        target_id: int | None = None,
        moderator_id: int | None = None,
        channel_id: int | None = None,
        reason: str | None = None,
        duration_seconds: int | None = None,
        message_id: int | None = None,
        matched_word: str | None = None,
        status: str = "success",
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO moderation_actions (
                action_type, target_id, moderator_id, channel_id, reason,
                duration_seconds, message_id, matched_word, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                action_type,
                target_id,
                moderator_id,
                channel_id,
                reason,
                duration_seconds,
                message_id,
                matched_word,
                status,
                self._now(),
            ),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def get_stats(self, target_id: int) -> dict[str, int]:
        row = self.connection.execute(
            """
            SELECT
                SUM(CASE WHEN action_type = 'warn' AND status = 'success' THEN 1 ELSE 0 END) AS warns,
                SUM(CASE WHEN action_type = 'mute' AND status = 'success' THEN 1 ELSE 0 END) AS mutes,
                SUM(CASE WHEN action_type = 'auto_delete' AND status = 'success' THEN 1 ELSE 0 END) AS auto_deletes
            FROM moderation_actions
            WHERE target_id = ?
            """,
            (target_id,),
        ).fetchone()
        return {
            "warns": int(row["warns"] or 0),
            "mutes": int(row["mutes"] or 0),
            "auto_deletes": int(row["auto_deletes"] or 0),
        }

    def get_actions(
        self, *, target_id: int | None = None, limit: int = 10
    ) -> list[dict[str, Any]]:
        if target_id is None:
            rows = self.connection.execute(
                "SELECT * FROM moderation_actions ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        else:
            rows = self.connection.execute(
                "SELECT * FROM moderation_actions WHERE target_id = ? ORDER BY id DESC LIMIT ?",
                (target_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_blocked_words(self) -> list[str]:
        rows = self.connection.execute(
            "SELECT word FROM blocked_words ORDER BY word_norm"
        ).fetchall()
        return [str(row["word"]) for row in rows]

    def add_blocked_word(self, word: str, moderator_id: int) -> bool:
        display_word = " ".join(word.split())
        normalized_word = normalize_text(display_word)
        if not normalized_word:
            raise ValueError("Нельзя добавить пустое слово.")
        try:
            self.connection.execute(
                "INSERT INTO blocked_words (word, word_norm, added_by, created_at) VALUES (?, ?, ?, ?)",
                (display_word, normalized_word, moderator_id, self._now()),
            )
            self.connection.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def remove_blocked_word(self, word: str) -> str | None:
        normalized_word = normalize_text(word)
        row = self.connection.execute(
            "SELECT word FROM blocked_words WHERE word_norm = ?", (normalized_word,)
        ).fetchone()
        if row is None:
            return None
        self.connection.execute(
            "DELETE FROM blocked_words WHERE word_norm = ?", (normalized_word,)
        )
        self.connection.commit()
        return str(row["word"])

    def close(self) -> None:
        self.connection.close()
