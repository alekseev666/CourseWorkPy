"""Общее чтение и запись схем для Qt и FastAPI"""

import json
import os
from contextlib import contextmanager, nullcontext
from tempfile import NamedTemporaryFile

from filelock import FileLock, Timeout

from core.schemes import read_scheme


@contextmanager
def checked_file(path, previous):
    """Блокирует файл и проверяет его версию перед изменением"""
    # Один и тот же lock используется в браузере и настольном приложении
    try:
        with FileLock(str(path) + ".lock", timeout=0):
            if previous is not None and (not path.exists() or read_scheme(path) != previous):
                raise ValueError("Файл изменился или был удалён — откройте его заново")
            yield
    except Timeout as error:
        raise ValueError("Файл занят другим приложением") from error


def write_scheme(path, document, previous=None, locked=False):
    """Записывает JSON через временный файл в той же папке"""
    with (nullcontext() if locked else checked_file(path, previous)):
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
                temporary = file.name
                json.dump(document, file, ensure_ascii=False, indent=2)
                file.write("\n")
            # Замена готовым файлом не оставляет частично записанный JSON
            os.replace(temporary, path)
        finally:
            if temporary is not None and os.path.exists(temporary):
                os.unlink(temporary)
