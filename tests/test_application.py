import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox, QPlainTextEdit, QStatusBar

from storage.app_log import configure_logging, log
from ui.dialogs import StepDialog
from ui.main_window import MarkovWindow
from storage.database import Database
from ui.theme import apply_theme


class WindowTests(unittest.TestCase):
    """Проверки окна без подключения к настоящей базе"""
    @classmethod
    def setUpClass(cls):
        """Создаёт общий объект QApplication для тестов"""
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

    def setUp(self):
        """Создаёт отдельное окно для каждого теста"""
        self.window = MarkovWindow()
        self.addCleanup(self.window.close)

    def test_text_file_playback_and_export(self):
        """Проверяет открытие текста, воспроизведение и экспорт"""
        window = self.window
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "in.txt"
            path.write_text("Привет  , мир !", encoding="utf-8-sig")
            with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                window.open_text()
            window.scheme_box.setCurrentIndex(window.scheme_box.findData("2"))
            window.run_button.click()
            self.assertEqual(window.step_model.rowCount(), 3)
            dialog = StepDialog(window, window.history, 0)
            dialog.forward.click()
            dialog.play.click()
            self.assertTrue(dialog.timer.isActive())
            dialog.timer.timeout.emit()
            self.assertEqual(dialog.after.toPlainText(), "Привет, мир!")
            self.assertFalse(dialog.timer.isActive())
            dialog.back.click()
            self.assertEqual(dialog.row, 1)
            path = Path(directory) / "out"
            with patch("ui.main_window.QFileDialog.getSaveFileName", return_value=(str(path), "")):
                window.save_text()
            self.assertEqual(path.with_suffix(".txt").read_text(encoding="utf-8"), "Привет, мир!")

    def test_step_highlights_follow_the_actual_edit(self):
        """Проверяет подсветку фактической замены, в том числе рядом с эмодзи"""
        window = self.window
        window.open_draft("", "кот=кит\n!=*")
        window.text_edit.setPlainText("😀кот кот!")
        window.process_text()
        model = window.step_model
        self.assertEqual(model.preview(0, 2), ("😀к", "о", "т кот!"))
        self.assertEqual(model.preview(1, 3), ("😀кит к", "и", "т!"))
        dialog = StepDialog(window, window.history, 0)
        self.addCleanup(dialog.close)
        selection = dialog.before.extraSelections()[0]
        self.assertEqual((selection.cursor.selectionStart(), selection.cursor.selectedText()), (3, "о"))
        dialog.forward.click()
        selection = dialog.after.extraSelections()[0]
        self.assertEqual(selection.cursor.selectionStart(), 7)
        dialog.forward.click()
        selection = dialog.before.extraSelections()[0]
        self.assertEqual(selection.cursor.selectedText(), "!")
        self.assertEqual(dialog.after.toPlainText(), "😀кит кит")
        self.assertEqual(dialog.after.marker.position(), 9)
        self.assertEqual(model.preview(2, 3)[1], "|")
        dialog.back.click()
        self.assertIsNone(dialog.after.marker)
        self.assertIsNone(window.findChild(QStatusBar))

    def test_long_context_and_insertion_after_restoring_history(self):
        """Проверяет подсветку вставки после восстановления истории"""
        from core.markov import restore_steps

        source = "я" * 200 + "!"
        history = restore_steps(source, [("!", "!текст*")], [1])
        model = self.window.step_model
        model.set_steps(history, ["! = !текст*"])
        self.assertEqual(model.preview(0, 3), ("…" + "я" * 31 + "!", "текст", ""))
        dialog = StepDialog(self.window, history, 0)
        self.addCleanup(dialog.close)
        self.assertEqual(dialog.before.marker.position(), 201)
        selection = dialog.after.extraSelections()[0]
        self.assertEqual(selection.cursor.selectedText(), "текст")

    def test_json_without_database(self):
        """Проверяет сохранение и открытие схем без PostgreSQL"""
        window = self.window
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Буквы.json"
            window.open_draft("", "а=б*\nкот=")
            window.text_edit.setPlainText("аа")
            with patch("ui.main_window.QFileDialog.getSaveFileName", return_value=(str(path), "")):
                window.save_scheme()
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"rules": ["а=б*", "кот="]})
            window.open_draft("", "")
            with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                window.open_scheme()
            window.process_text()
            self.assertEqual(window.result, "ба")
            self.assertEqual(window.rules_text(), "а=б*\nкот=")
            path.write_text('{"rules": ["а=в"]}', encoding="utf-8")
            with patch("ui.main_window.QMessageBox.warning") as warning:
                with patch("ui.main_window.QFileDialog.getSaveFileName", return_value=(str(path), "")):
                    window.save_scheme()
                self.assertIn("изменился", warning.call_args.args[2])
                with patch("ui.main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
                    window.delete_scheme()
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["rules"], ["а=в"])
            path.write_text('{"rules": [42]}', encoding="utf-8")
            with patch("ui.main_window.QMessageBox.warning") as warning:
                with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                    window.open_scheme()
            self.assertEqual(window.rules_text(), "а=б*\nкот=")
            self.assertIn("Не удалось открыть", warning.call_args.args[2])

    def test_database_failure_leaves_result_available(self):
        """Проверяет доступность результата при ошибке базы"""
        window = self.window
        window.database = Database("test")
        window.text_edit.setPlainText("user-private-source")
        def save_run(database, *args):
            """Имитирует недоступную базу при сохранении"""
            raise psycopg.OperationalError("private-password")

        with patch.object(Database, "save_run", save_run):
            with self.assertLogs("nam", level="ERROR") as captured:
                window.process_text()
        self.assertTrue(window.save_action.isEnabled())
        self.assertIn("не сохранён", window.result_panel.title())
        self.assertNotIn("private", " ".join(captured.output))

    def test_nonbreaking_space_is_distinct_from_regular_space(self):
        """Проверяет различие обычного и неразрывного пробелов"""
        window = self.window
        window.open_draft("", "\u00a0->-*")
        window.text_edit.setPlainText("а б\nв\u00a0г")
        window.process_text()
        self.assertEqual(window.result, "а б\nв-г")

    def test_log_file_and_level_filter(self):
        """Проверяет запись журнала и фильтр предупреждений"""
        window = self.window
        with tempfile.TemporaryDirectory() as directory:
            with patch("storage.app_log.QStandardPaths.writableLocation", return_value=directory):
                window.log_path = configure_logging()
            handler = log.handlers[-1]
            try:
                window.open_draft("", "private-invalid-rule")
                with patch("ui.main_window.QMessageBox.warning"):
                    window.process_text()
                window.open_draft("", "a->b")
                window.text_edit.setPlainText("private-source")
                window.process_text()
                content = window.log_path.read_text(encoding="utf-8")
                self.assertIn(" | INFO | ", content)
                self.assertIn(" | WARNING | ", content)
                self.assertNotIn("private", content)
                filtered = []

                def select_warnings():
                    """Выбирает предупреждения в открытом диалоге журнала"""
                    dialog = QApplication.activeModalWidget()
                    dialog.findChild(QComboBox).setCurrentText("WARNING")
                    filtered.append(dialog.findChild(QPlainTextEdit).toPlainText())
                    dialog.accept()

                QTimer.singleShot(0, select_warnings)
                window.open_log()
                self.assertIn(" | WARNING | ", filtered[0])
                self.assertNotIn(" | INFO | ", filtered[0])
            finally:
                log.removeHandler(handler)
                handler.close()


@unittest.skipUnless(os.getenv("NAM_TEST_DATABASE"), "Для теста PostgreSQL задайте NAM_TEST_DATABASE")
class PostgresTests(unittest.TestCase):
    """Проверки приложения с настоящей базой PostgreSQL"""
    @classmethod
    def setUpClass(cls):
        """Готовит Qt и читает имя тестовой базы"""
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)
        cls.dbname = os.environ["NAM_TEST_DATABASE"]

    def setUp(self):
        """Создаёт временную схему базы для одного теста"""
        # Отдельная схема для каждого теста, включая параллельные прогоны
        conn = psycopg.connect(
            dbname=self.dbname, host=os.getenv("PGHOST", "127.0.0.1"),
            port=os.getenv("PGPORT", "55432"), user=os.getenv("PGUSER", "nam"),
            password=os.getenv("PGPASSWORD", "nam"), autocommit=True,
        )
        self.addCleanup(conn.close)
        schema = "nam_test_" + uuid4().hex
        identifier = sql.Identifier(schema)
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
        self.addCleanup(conn.execute, sql.SQL("DROP SCHEMA {} CASCADE").format(identifier))
        env = patch.dict(os.environ, {"PGOPTIONS": f"-c search_path={schema}"})
        env.start()
        self.addCleanup(env.stop)
        self.db = Database(self.dbname)

    def test_database_only_creates_run_history(self):
        """Проверяет состав таблиц в базе"""
        with self.db.connection() as conn:
            tables = conn.execute("""SELECT tablename FROM pg_tables
                                     WHERE schemaname = current_schema()""").fetchall()
        self.assertEqual(tables, [("nam_runs",)])

    def test_saved_scheme_and_history_after_reopening(self):
        """Проверяет восстановление запуска после изменения и удаления схемы"""
        window = MarkovWindow(self.db)
        self.addCleanup(window.close)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = str(Path(directory.name) / "Пример.json")
        window.open_draft("", "а->б*")
        window.text_edit.setPlainText("аа")
        with patch("ui.main_window.QFileDialog.getSaveFileName", return_value=(path, "")):
            window.save_scheme()
        window.run_button.click()
        window.rules_edit.setPlainText("а->в")
        with patch("ui.main_window.QFileDialog.getSaveFileName", return_value=(path, "")):
            window.save_scheme()
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(path, "")):
            window.open_scheme()
        self.assertEqual(window.rules_text(), "а->в")
        with patch("ui.main_window.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            window.delete_scheme()
        window.close()
        other = MarkovWindow(Database(self.dbname))
        self.addCleanup(other.close)
        with patch("ui.main_window.choose_run", side_effect=lambda parent, rows, reasons: rows[0][0]):
            other.open_history()
        self.assertEqual(other.rules_text(), "а->б*")
        self.assertEqual(other.result, "ба")
        self.assertEqual(other.history, [(1, "аа", "ба")])
        self.assertEqual(other.step_model.rowCount(), 1)
        self.assertEqual(len(self.db.list_runs()), 1)

    def test_history_with_limit_empty_result_and_no_steps(self):
        """Проверяет сохранение истории для разных причин остановки"""
        window = MarkovWindow(self.db)
        self.addCleanup(window.close)
        for source, rules, reason in (("x", "x->x", "limit"), ("x", "x->", "no_match"),
                                      ("другой", "x->y", "no_match")):
            with self.subTest(source=source, rules=rules):
                window.open_draft("", rules)
                window.text_edit.setPlainText(source)
                window.process_text()
                original = window.history
                result = window.result
                window.clear_result()
                with patch("ui.main_window.choose_run", side_effect=lambda parent, rows, reasons: rows[0][0]):
                    window.open_history()
                self.assertEqual(self.db.list_runs()[0][-1], reason)
                self.assertEqual(window.history, original)
                self.assertEqual(window.result, result)
                self.assertEqual(window.save_action.isEnabled(), reason != "limit")
