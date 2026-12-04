"""Чтение и запись одного файла со схемой Маркова"""

import json
from contextlib import contextmanager

from PySide6.QtCore import QIODevice, QLockFile, QSaveFile

from schemes import read_scheme


@contextmanager
def checked_file(path, previous):
    # Два окна могут редактировать одну схему
    lock = QLockFile(str(path) + ".lock")
    if not lock.tryLock(0):
        raise ValueError("Файл занят другим окном")
    try:
        if previous is not None and (not path.exists() or read_scheme(path) != previous):
            raise ValueError("Файл изменился или был удалён. Откройте его заново")
        yield
    finally:
        lock.unlock()


def write_scheme(path, document, previous=None):
    text = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    data = text.encode("utf-8")
    with checked_file(path, previous):
        file = QSaveFile(str(path))
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError("Не удалось открыть файл для записи")
        if file.write(data) != len(data) or not file.commit():
            raise OSError("Не удалось записать схему")
