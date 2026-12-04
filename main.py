"""Точка входа: проверяет конфигурацию и запускает Дюну."""

from __future__ import annotations

import logging
import sys

from dune.bot import DuneBot
from dune.config import ConfigError, Settings
from dune.database import Database
from dune.logger import configure_logging
from dune.phrases import PhraseBook, PhraseFileError


def main() -> int:
    # Сначала создаём папку логов, чтобы ошибки конфигурации тоже попали в файл.
    from pathlib import Path

    root_dir = Path(__file__).resolve().parent
    logger = configure_logging(root_dir / "logs")

    database: Database | None = None
    try:
        settings = Settings.load(root_dir)
        phrases = PhraseBook.load(settings.phrases_path)
        database = Database(settings.database_path)

        logger.info(
            "Фразы загружены: warn=%d, mute=%d.",
            len(phrases.categories["warn"]),
            len(phrases.categories["mute"]),
        )
        logger.info(
            "Запрещённых слов загружено: %d.", len(database.get_blocked_words())
        )

        bot = DuneBot(settings, database, phrases, logger)
        bot.run(settings.token, log_handler=None, root_logger=False)
        return 0
    except (ConfigError, PhraseFileError) as error:
        logger.critical("Проверка настроек не пройдена: %s", error)
        return 2
    except KeyboardInterrupt:
        logger.info("Остановка по запросу пользователя.")
        return 0
    except Exception:
        logger.exception("Критическая ошибка запуска Дюны.")
        return 1
    finally:
        if database is not None:
            try:
                database.close()
            except Exception:
                logger.exception("Не удалось корректно закрыть базу данных.")


if __name__ == "__main__":
    sys.exit(main())
