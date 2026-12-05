"""Запуск приложения"""

import sys

from PySide6.QtWidgets import QApplication

from storage.app_log import configure_logging, log
from storage.database import Database
from ui.main_window import MarkovWindow
from ui.theme import apply_theme


def main():
    """Создаёт окно и запускает цикл событий Qt"""
    app = QApplication(sys.argv)
    app.setApplicationName("NAM_coursework")
    apply_theme(app)
    log_path = configure_logging()
    log.info("Приложение запущено")
    app.aboutToQuit.connect(lambda: log.info("Приложение закрыто"))
    window = MarkovWindow(Database(), log_path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
