"""Графическое приложение для работы с текстом"""

from pathlib import Path
from time import perf_counter

import psycopg

from PySide6.QtCore import QEventLoop, QIODevice, QSaveFile, Qt, QThread
from PySide6.QtGui import QBrush, QColor, QKeySequence, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QFileDialog,
    QGraphicsScene, QGraphicsView, QGroupBox, QHeaderView, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QTableView, QTabWidget, QToolButton,
    QVBoxLayout, QWidget,
)

from storage.app_log import log
from ui.dialogs import StepDialog, choose_run, editor_text, show_log
from core.help import HELP
from core.markov import count_rule_uses, restore_steps, run_with_steps
from storage.scheme_files import checked_file, write_scheme
from core.schemes import EXAMPLES_DIR, SCHEMES, encode_part, parse_scheme, read_scheme
from ui.step_table import StepDelegate, StepTable
from ui.theme import editor_font

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

STOP_MESSAGES = {
    "no_match": "Подходящих правил больше нет",
    "final_rule": "Сработало заключительное правило",
    "limit": "Достигнут лимит подстановок — показан промежуточный текст",
}

class DatabaseTask(QThread):
    """Выполняет запрос к базе в отдельном потоке Qt"""
    def __init__(self, operation, args):
        """Запоминает операцию и её аргументы"""
        super().__init__()
        self.operation = operation
        self.args = args
        self.value = None
        self.error = None

    def run(self):
        """Выполняет запрос и сохраняет результат или исключение"""
        try:
            self.value = self.operation(*self.args)
        except Exception as error:
            # Исключение из потока передаём вызывающему окну
            self.error = error

class RuleChart(QGraphicsView):
    """Рисует диаграмму количества срабатываний правил"""

    def __init__(self):
        """Создаёт сцену для диаграммы"""
        super().__init__()
        self.plot = QGraphicsScene(self)
        self.setScene(self.plot)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.show_empty()

    def add_label(self, text, x, y):
        """Добавляет текстовую подпись на сцену"""
        label = self.plot.addSimpleText(text, self.font())
        label.setPos(x, y)
        label.setBrush(self.palette().text())
        return label

    def show_empty(self):
        """Очищает диаграмму и показывает сообщение об отсутствии данных"""
        self.plot.clear()
        self.plot.setSceneRect(0, 0, 320, 48)
        self.add_label("Пока нет данных для диаграммы", 14, 14)

    def show_counts(self, labels, counts):
        """Рисует полосы по числу срабатываний каждого правила"""
        self.plot.clear()
        left, top, width, row_height = 110, 56, 310, 30
        bottom = top + row_height * len(counts)
        maximum = max(1, max(counts))
        grid_pen = QPen(self.palette().midlight().color())
        brush = QBrush(QColor("#28685a"))
        bar_pen = QPen(Qt.PenStyle.NoPen)
        self.add_label("Число срабатываний", left, 10)
        self.plot.setSceneRect(0, 0, left + width + 65, bottom + 12)

        # Все полосы рисуются в одном масштабе
        for value in sorted({0, maximum // 2, maximum}):
            x = left + value * width / maximum
            self.plot.addLine(x, top, x, bottom, grid_pen)
            self.add_label(str(value), x - 4, top - 23)

        for number, (label, count) in enumerate(zip(labels, counts), start=1):
            y = top + (number - 1) * row_height + 6
            bar_width = count * width / maximum
            self.add_label(f"Правило {number}", 10, y).setToolTip(label)
            if count:
                bar = self.plot.addRect(left, y + 1, bar_width, 18, bar_pen, brush)
                bar.setToolTip(label)
            self.add_label(str(count), left + bar_width + 7, y).setToolTip(label)

        self.verticalScrollBar().setValue(0)
        self.horizontalScrollBar().setValue(0)

class MarkovWindow(QMainWindow):
    """Главное окно редактора и просмотра результата"""
    def __init__(self, database=None, log_path=None):
        """Создаёт главное окно, меню и рабочие панели"""
        super().__init__()
        self.setWindowTitle("Алгорифмы Маркова")
        self.resize(1060, 680)
        self.setMinimumSize(860, 600)
        self.custom_rules = ""
        self.draft_name = ""
        self.scheme_path = None
        self.scheme_document = {}
        self.database = database
        self.log_path = log_path
        self.history = []
        self.result = None

        file_menu = self.menuBar().addMenu("Файл")
        self.open_action = file_menu.addAction("Открыть текст…")
        self.open_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Open))
        self.open_action.triggered.connect(self.open_text)
        self.save_action = file_menu.addAction("Сохранить результат…")
        self.save_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Save))
        self.save_action.triggered.connect(self.save_text)
        file_menu.addSeparator()
        file_menu.addAction("Выход", self.close)

        scheme_menu = self.menuBar().addMenu("Схемы")
        scheme_menu.addAction("Новая схема", lambda: self.open_draft("", ""))
        scheme_menu.addAction("Открыть JSON…", self.open_scheme)
        scheme_menu.addAction("Сохранить JSON…", self.save_scheme)
        self.delete_action = scheme_menu.addAction("Удалить открытую схему…", self.delete_scheme)
        view_menu = self.menuBar().addMenu("Просмотр")
        view_menu.addAction("История запусков…", self.open_history)
        self.steps_action = view_menu.addAction("Воспроизвести шаги…", lambda: self.show_step(0))
        view_menu.addAction("Журнал событий…", self.open_log)

        help_menu = self.menuBar().addMenu("Справка")
        help_menu.addAction("О приложении и работе с ним", self.open_help)

        page = QWidget()
        self.setCentralWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 12, 18, 16)
        layout.setSpacing(10)

        title = QLabel("Алгорифмы Маркова")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        # Ширину редакторов можно менять, потянув за разделитель
        columns = QSplitter(Qt.Orientation.Horizontal)
        columns.setChildrenCollapsible(False)
        columns.setHandleWidth(12)
        columns.addWidget(self.build_input_panel())
        self.result_panel = self.build_result_panel()
        columns.addWidget(self.result_panel)
        columns.setStretchFactor(0, 4)
        columns.setStretchFactor(1, 6)
        columns.setSizes([400, 600])
        layout.addWidget(columns, 1)

        self.text_edit.textChanged.connect(self.clear_result)
        self.rules_edit.textChanged.connect(self.rules_changed)
        self.scheme_box.currentIndexChanged.connect(self.change_scheme)
        self.change_scheme()
        self.text_edit.setFocus()

    def build_input_panel(self):
        """Собирает редакторы исходного текста и схемы"""
        panel = QGroupBox("Исходные данные")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        text_label = QLabel("Исходный текст")
        text_label.setObjectName("fieldLabel")
        self.text_edit = QPlainTextEdit()
        self.text_edit.setAccessibleName("Исходный текст")
        text_header = QHBoxLayout()
        text_header.addWidget(text_label)
        text_header.addStretch()
        open_button = QToolButton()
        open_button.setDefaultAction(self.open_action)
        open_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        text_header.addWidget(open_button)
        layout.addLayout(text_header)
        layout.addWidget(self.text_edit, 3)

        scheme_label = QLabel("Схема подстановок")
        scheme_label.setObjectName("fieldLabel")
        self.scheme_box = QComboBox()
        self.scheme_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.scheme_box.setMinimumContentsLength(20)
        for key, (name, _) in SCHEMES.items():
            self.scheme_box.addItem(name, key)
        self.scheme_box.addItem("Свои правила", "0")
        layout.addWidget(scheme_label)
        layout.addWidget(self.scheme_box)

        self.rules_edit = QPlainTextEdit()
        self.rules_edit.setObjectName("rulesEditor")
        self.rules_edit.setFont(editor_font())
        self.rules_edit.setAccessibleName("Правила подстановки")
        layout.addWidget(self.rules_edit, 2)

        self.run_button = QPushButton("Выполнить")
        self.run_button.setObjectName("runButton")
        self.run_button.setShortcut(QKeySequence("Ctrl+Return"))
        self.run_button.clicked.connect(self.process_text)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(self.run_button)
        layout.addLayout(actions)
        return panel

    def build_result_panel(self):
        """Собирает результат, таблицу шагов и диаграмму"""
        panel = QGroupBox("Результат")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        result_header = QHBoxLayout()
        self.result_hint = QLabel("")
        self.result_hint.setObjectName("hint")
        self.result_hint.setWordWrap(True)
        result_header.addWidget(self.result_hint, 1)
        save_button = QToolButton()
        save_button.setDefaultAction(self.save_action)
        save_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        result_header.addWidget(save_button)
        layout.addLayout(result_header)

        self.result_edit = QPlainTextEdit()
        self.result_edit.setAccessibleName("Результат")
        self.result_edit.setReadOnly(True)
        layout.addWidget(self.result_edit, 2)

        self.tabs = QTabWidget()
        self.step_model = StepTable()
        self.table = QTableView()
        self.table.setModel(self.step_model)
        self.step_delegate = StepDelegate(self.table)
        self.table.setItemDelegateForColumn(2, self.step_delegate)
        self.table.setItemDelegateForColumn(3, self.step_delegate)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.doubleClicked.connect(lambda index: self.show_step(index.row()))
        table_header = self.table.horizontalHeader()
        table_header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        self.chart = RuleChart()
        self.tabs.addTab(self.table, "Шаги")
        self.tabs.addTab(self.chart, "Диаграмма")
        layout.addWidget(self.tabs, 4)
        footer = QHBoxLayout()
        play_button = QToolButton()
        play_button.setDefaultAction(self.steps_action)
        play_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        footer.addStretch()
        footer.addWidget(play_button)
        layout.addLayout(footer)
        return panel

    def update_scheme_actions(self):
        """Разрешает удаление только открытого пользовательского файла"""
        saved = self.scheme_box.currentData() == "0" and self.scheme_path is not None
        self.delete_action.setEnabled(saved)

    def change_scheme(self):
        """Показывает правила выбранной схемы"""
        key = self.scheme_box.currentData()
        custom = key == "0"
        self.rules_edit.setReadOnly(not custom)
        self.scheme_box.setToolTip(self.scheme_box.currentText())
        self.update_scheme_actions()
        if custom:
            rules = self.custom_rules
        else:
            # Кавычки помогают увидеть пробелы в готовых правилах
            rules = "\n".join(f"{pattern!r} = {replacement!r}" for pattern, replacement in SCHEMES[key][1])
        self.rules_edit.setPlainText(rules)
        self.clear_result()

    def rules_changed(self):
        """Сохраняет изменения пользовательских правил и сбрасывает результат"""
        if self.scheme_box.currentData() == "0":
            self.custom_rules = editor_text(self.rules_edit)
            self.clear_result()

    def clear_result(self):
        """Сбрасывает вывод после изменения текста или правил"""
        self.history = []
        self.result = None
        self.result_edit.clear()
        self.step_model.set_steps([], [])
        self.chart.show_empty()
        self.result_panel.setTitle("Результат")
        self.result_hint.clear()
        self.tabs.setTabText(0, "Шаги")
        self.tabs.setTabToolTip(0, "")
        self.save_action.setEnabled(False)
        self.steps_action.setEnabled(False)

    def rules_text(self):
        """Возвращает правила в формате, который понимает разборщик"""
        key = self.scheme_box.currentData()

        # В готовой схеме правила берём из данных, а не из подписей
        if key == "0":
            return editor_text(self.rules_edit)

        return "\n".join(
            f"{encode_part(pattern)}={encode_part(replacement)}"
            for pattern, replacement in SCHEMES[key][1]
        )

    def open_draft(self, name, rules, path=None, document=None):
        """Открывает пользовательскую схему в редакторе"""
        self.draft_name = name
        self.scheme_path = path
        self.scheme_document = document if document is not None else {}
        self.custom_rules = rules
        index = self.scheme_box.findData("0")
        self.scheme_box.setItemText(index, f"Свои правила ({name})" if name else "Свои правила")
        self.scheme_box.setToolTip(self.scheme_box.currentText())
        if self.scheme_box.currentIndex() != index:
            self.scheme_box.setCurrentIndex(index)
        elif editor_text(self.rules_edit) != rules:
            self.change_scheme()
        else:
            self.update_scheme_actions()

    def db_call(self, operation, *args):
        """Ждём ответ в потоке БД, пока Qt продолжает перерисовывать окно"""
        task = DatabaseTask(operation, args)
        loop = QEventLoop()
        task.finished.connect(loop.quit)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            task.start()
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            task.wait()
        finally:
            QApplication.restoreOverrideCursor()
        if task.error is not None:
            if not isinstance(task.error, (psycopg.Error, ValueError, OSError)):
                raise task.error
            log.error("PostgreSQL: %s, %s, SQLSTATE=%s", operation.__name__,
                      type(task.error).__name__, getattr(task.error, "sqlstate", None))
            return False, None
        return True, task.value

    def database_available(self):
        """Проверяет, передан ли объект для работы с базой"""
        return self.database is not None

    def open_scheme(self):
        """Загружает схему из выбранного JSON-файла"""
        path, _ = QFileDialog.getOpenFileName(self, "Открыть схему", str(DATA_DIR), "Схемы (*.json)")
        if not path:
            return
        path = Path(path)
        try:
            document = read_scheme(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Схема", "Не удалось открыть файл схемы" if isinstance(error, OSError) else f"Не удалось открыть схему: {error}")
            return
        rules = "\n".join(document["rules"])
        if path.parent == EXAMPLES_DIR:
            self.open_draft(path.stem, rules, document=document)
        else:
            self.open_draft(path.stem, rules, path, document)

    def save_scheme(self):
        """Проверяет правила и сохраняет схему в JSON"""
        rules = self.rules_text()
        custom = self.scheme_box.currentData() == "0"
        try:
            parse_scheme(rules)
            DATA_DIR.mkdir(exist_ok=True)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Схема", "Не удалось создать папку схем" if isinstance(error, OSError) else str(error))
            return
        suggested = DATA_DIR / (self.scheme_box.currentText() + ".json")
        if custom:
            suggested = self.scheme_path or DATA_DIR / ((self.draft_name or "Схема") + ".json")
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить схему", str(suggested), "Схемы (*.json)")
        if not path:
            return
        path = Path(path)
        if path.suffix.lower() != ".json":
            path = Path(str(path) + ".json")
            if path.exists() and path != self.scheme_path:
                answer = QMessageBox.question(self, "Сохранить схему", f"Заменить файл «{path.name}»?",
                                              defaultButton=QMessageBox.StandardButton.No)
                if answer != QMessageBox.StandardButton.Yes:
                    return
        if path.parent == EXAMPLES_DIR:
            QMessageBox.warning(self, "Схема", "Выберите папку для своей копии готовой схемы")
            return
        document = self.scheme_document.copy() if custom else {}
        document["rules"] = rules.split("\n")
        previous = self.scheme_document if custom and path == self.scheme_path else None
        try:
            write_scheme(path, document, previous)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Схема", "Не удалось записать файл схемы" if isinstance(error, OSError) else f"Не удалось сохранить схему: {error}")
            return
        self.open_draft(path.stem, rules, path, document)
        log.info("Схема сохранена в JSON")

    def delete_scheme(self):
        """Удаляет открытый файл после подтверждения"""
        question = f"Удалить файл «{self.scheme_path.name}»?"
        if QMessageBox.question(self, "Удалить схему", question,
                                defaultButton=QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            with checked_file(self.scheme_path, self.scheme_document):
                self.scheme_path.unlink()
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Схема", "Не удалось удалить файл схемы" if isinstance(error, OSError) else f"Не удалось удалить схему: {error}")
            return
        self.open_draft("", self.rules_text())

    def open_history(self):
        """Загружает выбранный запуск и восстанавливает его шаги"""
        if not self.database_available():
            return
        ok, rows = self.db_call(self.database.list_runs)
        if not ok:
            QMessageBox.warning(self, "История запусков", "Не удалось открыть историю PostgreSQL")
            return
        if not rows:
            QMessageBox.information(self, "История запусков", "История запусков пока пуста")
            return
        run_id = choose_run(self, rows, STOP_MESSAGES)
        if run_id is None:
            return
        ok, record = self.db_call(self.database.load_run, run_id)
        if not ok or not record:
            QMessageBox.warning(self, "История запусков", "Не удалось прочитать выбранный запуск")
            return
        name, document, numbers, reason = record
        try:
            scheme = parse_scheme(document["rules"])
            history = restore_steps(document["source"], scheme, numbers)
            result = history.result
            if result != document["result"]:
                raise ValueError("Итог не совпадает с историей")
        except (ValueError, KeyError, TypeError):
            QMessageBox.warning(self, "История запусков", "Не удалось восстановить запись истории")
            log.error("Некорректная запись истории, запуск №%s", run_id)
            return
        for key, (title, rules) in SCHEMES.items():
            if title == name and rules == scheme:
                self.scheme_box.setCurrentIndex(self.scheme_box.findData(key))
                break
        else:
            self.open_draft(name, document["rules"])
        self.text_edit.setPlainText(document["source"])
        self.display_result(result, history, reason, scheme)
        log.info("Открыт запуск №%s", run_id)

    def open_help(self):
        """Показывает инструкцию по работе с приложением"""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox

        dialog = QDialog(self)
        dialog.setWindowTitle("Справка")
        dialog.resize(720, 550)
        layout = QVBoxLayout(dialog)
        guide = QPlainTextEdit(readOnly=True)
        guide.setPlainText(HELP)
        layout.addWidget(guide)
        buttons = QDialogButtonBox()
        buttons.addButton("Закрыть", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    def open_log(self):
        """Открывает локальный журнал приложения"""
        if self.log_path is None:
            QMessageBox.information(self, "Журнал событий", "Файл журнала недоступен — события выводятся в консоль")
        else:
            show_log(self, self.log_path)

    def process_text(self):
        """Запускает алгорифм и обновляет таблицу и диаграмму"""
        rules = self.rules_text()
        try:
            scheme = parse_scheme(rules)
        except ValueError as error:
            log.warning("Обработка отменена из-за ошибки в правилах")
            QMessageBox.warning(self, "Схема", str(error))
            self.rules_edit.setFocus()
            return

        source = editor_text(self.text_edit)
        start = perf_counter()
        try:
            text, history, reason = run_with_steps(source, scheme)
        except (ValueError, RuntimeError, MemoryError) as error:
            log.error("Ошибка обработки: %s", type(error).__name__)
            QMessageBox.warning(self, "Обработка", str(error) if not isinstance(error, MemoryError) else "Недостаточно памяти для обработки")
            return
        elapsed = (perf_counter() - start) * 1000
        self.display_result(text, history, reason, scheme)
        log.info("Обработка завершена: шагов=%d, остановка=%s, время=%.2f мс", len(history), reason, elapsed)
        if self.database:
            name = self.scheme_box.currentText()
            if self.scheme_box.currentData() == "0":
                name = self.draft_name or "Свои правила"
            ok, run_id = self.db_call(self.database.save_run, name,
                                      source, rules, text, history.numbers, reason)
            if ok:
                log.info("Запуск №%s сохранён в истории", run_id)
            else:
                self.result_panel.setTitle(self.result_panel.title() + " · запуск не сохранён в истории")

    def display_result(self, text, history, reason, scheme):
        """Обновляет результат, таблицу и диаграмму после запуска"""
        self.history = history
        self.steps_action.setEnabled(bool(history))
        self.result_edit.setPlaceholderText("Пустая строка")
        self.result_edit.setPlainText(text)
        # При лимите показываем текст, но не даём сохранить его как готовый результат
        self.result = text if reason != "limit" else None
        self.save_action.setEnabled(self.result is not None)
        self.result_panel.setTitle("Промежуточный результат (лимит шагов)" if reason == "limit" else "Результат")
        self.tabs.setTabText(0, f"Шаги ({len(history)})")
        self.tabs.setTabToolTip(0, STOP_MESSAGES[reason])
        self.result_hint.setText(f"Подстановок: {len(history)}\n{STOP_MESSAGES[reason]}")

        labels = [f"{pattern!r} = {replacement!r}" for pattern, replacement in scheme]
        self.step_model.set_steps(history, labels)
        self.table.scrollToTop()
        self.chart.show_counts(labels, count_rule_uses(scheme, self.history))

    def show_step(self, row):
        """Открывает окно воспроизведения с выбранной строки"""
        dialog = StepDialog(self, self.history, row)
        dialog.exec()
        dialog.deleteLater()

    def open_text(self):
        """Читает исходный текст из файла UTF-8"""
        path, _ = QFileDialog.getOpenFileName(self, "Открыть текст", "", "Текст (*.txt)")
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            log.warning("Файл содержит некорректный UTF-8")
            QMessageBox.warning(self, "Не удалось открыть файл", "Выбери текстовый файл в кодировке UTF-8")
        except OSError as error:
            log.error("Ошибка чтения файла, errno=%s", error.errno)
            QMessageBox.warning(self, "Не удалось открыть файл", "Не удалось прочитать текстовый файл")
        else:
            self.text_edit.setPlainText(text)
            log.info("Исходный текст открыт из файла")

    def save_text(self):
        """Сохраняет готовый результат в текстовый файл"""
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить результат", "результат.txt", "Текст (*.txt)")
        if not path:
            return
        if not Path(path).suffix:
            path += ".txt"
        file = QSaveFile(path)
        if file.open(QIODevice.OpenModeFlag.WriteOnly):
            data = self.result.encode("utf-8")
            if file.write(data) == len(data) and file.commit():
                log.info("Результат сохранён в файл")
                return
        log.error("Ошибка записи файла, код Qt=%s", file.error().name)
        QMessageBox.warning(self, "Не удалось сохранить файл", "Не удалось записать текстовый файл")
