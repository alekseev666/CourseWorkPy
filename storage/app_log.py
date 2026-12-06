"""Локальный журнал приложения"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

try:
    from PySide6.QtCore import QStandardPaths
except ImportError:
    QStandardPaths = None


log = logging.getLogger("nam")


def configure_logging(folder=None):
    """Настраивает журнал с ограничением размера файла"""
    if folder is None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation) if QStandardPaths else Path.home() / ".nam"
    folder = Path(folder)
    path = folder / "app.log"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
        path = None
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    if path is None:
        log.error("Файл журнала недоступен — события выводятся в консоль")
    return path
