"""Rotating file log setup (D21). Never log passwords, tokens or keystrokes."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import logs_dir

LOGGER_NAME = "lumadesk"
MAX_BYTES = 1_000_000
BACKUPS = 3


def setup_logging(data_dir: Path | str, level: int = logging.INFO) -> Path:
    """Attach a rotating file handler to the 'lumadesk' logger and return the log path."""
    path = logs_dir(Path(data_dir)) / "lumadesk.log"
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler) and handler.baseFilename == str(path.resolve()):
            return path
        logger.removeHandler(handler)
        handler.close()
    handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    logger.addHandler(handler)
    return path


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)
