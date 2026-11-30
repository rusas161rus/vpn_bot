"""Настройка логирования приложения."""

from __future__ import annotations

import logging


def setup_logging(level: str) -> None:
    """Единый формат логов в stdout контейнера."""

    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # Эти библиотеки на INFO пишут слишком много служебного шума.
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("aiohttp").setLevel(logging.WARNING)
