import sys
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, Qt
from PySide6.QtGui import QFont, QKeySequence, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog,
    QGraphicsScene, QGraphicsView, QGroupBox, QHeaderView, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from markov import MAX_STEPS, count_rule_uses, run_with_steps
from schemes import SCHEMES, parse_scheme


STOP_MESSAGES = {
    "no_match": "Подходящих правил больше нет.",
    "final_rule": "Сработало заключительное правило.",
    "limit": f"Достигнут лимит в {MAX_STEPS} подстановок. Показан промежуточный текст.",
}


class RuleChart(QGraphicsView):
    """Рисует диаграмму количества срабатываний правил."""

    def __init__(self):
        super().__init__()
        self.plot = QGraphicsScene(self)
        self.setScene(self.plot)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.show_empty()

    def add_label(self, text, x, y):
        label = self.plot.addSimpleText(text, self.font())
        label.setPos(x, y)
        label.setBrush(self.palette().text())
        return label

    def show_empty(self):
        self.plot.clear()
        self.plot.setSceneRect(0, 0, 320, 48)
        self.add_label("Пока нет данных для диаграммы.", 14, 14)

    def show_counts(self, labels, counts):
        self.plot.clear()
        left, top, width, row_height = 90, 48, 310, 28
        bottom = top + row_height * len(counts)
        maximum = max(1, max(counts))
        grid_pen = QPen(self.palette().midlight().color())
        brush = self.palette().highlight()
        bar_pen = QPen(Qt.PenStyle.NoPen)
        self.add_label("Число срабатываний", left, 10)
        self.plot.setSceneRect(0, 0, left + width + 44, bottom + 12)

        # Все полосы рисуются в одном масштабе.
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
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Алгорифмы Маркова")
        self.resize(990, 620)
        self.setMinimumSize(860, 520)
        self.custom_rules = ""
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

        page = QWidget()
        self.setCentralWidget(page)
        columns = QHBoxLayout(page)
        columns.setContentsMargins(8, 8, 8, 8)
        columns.addWidget(self.build_input_panel(), 4)
        columns.addWidget(self.build_result_panel(), 6)

        self.text_edit.textChanged.connect(self.clear_result)
        self.rules_edit.textChanged.connect(self.rules_changed)
        self.scheme_box.currentIndexChanged.connect(self.change_scheme)
        self.change_scheme()
        self.text_edit.setFocus()

    def build_input_panel(self):
        panel = QGroupBox("Исходные данные")
        layout = QVBoxLayout(panel)

        text_label = QLabel("Исходный текст")
        self.text_edit = QPlainTextEdit()
        self.text_edit.setAccessibleName("Исходный текст")
        self.text_edit.setPlaceholderText("Например, Мама мыла раму")
        layout.addWidget(text_label)
        layout.addWidget(self.text_edit, 3)

        scheme_label = QLabel("Схема подстановок")
        self.scheme_box = QComboBox()
        for key, (name, _) in SCHEMES.items():
            self.scheme_box.addItem(name, key)
        self.scheme_box.addItem("Свои правила", "0")
        layout.addWidget(scheme_label)
        layout.addWidget(self.scheme_box)

        self.rules_edit = QPlainTextEdit()
        self.rules_edit.setPlaceholderText("кот->пёс*")
        self.rules_edit.setAccessibleName("Правила подстановки")
        layout.addWidget(self.rules_edit, 2)

        self.rules_hint = QLabel(
            "Одно правило на строку, например кот->пёс. "
            "Пробелы учитываются. Звёздочка * в конце завершает обработку."
        )
        self.rules_hint.setWordWrap(True)
        layout.addWidget(self.rules_hint)

        self.run_button = QPushButton("Выполнить")
        self.run_button.setShortcut(QKeySequence("Ctrl+Return"))
        self.run_button.clicked.connect(self.process_text)
        layout.addWidget(self.run_button, alignment=Qt.AlignmentFlag.AlignRight)
        return panel

    def build_result_panel(self):
        panel = QGroupBox("Результат")
        layout = QVBoxLayout(panel)

        self.result_edit = QPlainTextEdit()
        self.result_edit.setAccessibleName("Результат")
        self.result_edit.setReadOnly(True)
        layout.addWidget(self.result_edit, 2)

        self.tabs = QTabWidget()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Шаг", "Правило", "До подстановки", "После подстановки"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setToolTip("Двойной щелчок открывает полный текст шага.")
        self.table.cellDoubleClicked.connect(self.show_step)
        table_header = self.table.horizontalHeader()
        table_header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        self.chart = RuleChart()
        self.tabs.addTab(self.table, "Шаги")
        self.tabs.addTab(self.chart, "Диаграмма")
        layout.addWidget(self.tabs, 4)
        return panel

    def change_scheme(self):
        """Показывает правила выбранной схемы."""
        key = self.scheme_box.currentData()
        custom = key == "0"
        self.rules_edit.setReadOnly(not custom)
        self.rules_hint.setVisible(custom)
        if custom:
            rules = self.custom_rules
        else:
            # Кавычки помогают увидеть пробелы в готовых правилах.
            rules = "\n".join(f"{pattern!r} → {replacement!r}" for pattern, replacement in SCHEMES[key][1])
        self.rules_edit.setPlainText(rules)
        self.clear_result()

    def rules_changed(self):
        if self.scheme_box.currentData() == "0":
            self.custom_rules = self.rules_edit.toPlainText()
            self.clear_result()

    def clear_result(self):
        """Сбрасывает вывод после изменения текста или правил."""
        self.history = []
        self.result = None
        self.result_edit.clear()
        self.result_edit.setPlaceholderText("Результат появится после выполнения")
        self.table.setRowCount(0)
        self.chart.show_empty()
        self.statusBar().showMessage("Готово к обработке")
        self.save_action.setEnabled(False)

    def process_text(self):
        """Запускает алгорифм и обновляет таблицу и диаграмму."""
        key = self.scheme_box.currentData()
        try:
            if key == "0":
                scheme = parse_scheme(self.rules_edit.toPlainText())
            else:
                scheme = SCHEMES[key][1]
        except ValueError as error:
            self.statusBar().showMessage(str(error))
            self.rules_edit.setFocus()
            return

        text, self.history, reason = run_with_steps(self.text_edit.toPlainText(), scheme)
        self.result_edit.setPlaceholderText("Пустая строка")
        self.result_edit.setPlainText(text)
        self.result = text if reason != "limit" else None
        self.save_action.setEnabled(self.result is not None)
        self.statusBar().showMessage(f"Шагов: {len(self.history)}. {STOP_MESSAGES[reason]}")

        labels = [f"{pattern!r} → {replacement!r}" for pattern, replacement in scheme]
        self.fill_table(labels)
        self.chart.show_counts(labels, count_rule_uses(scheme, self.history))

    def fill_table(self, labels):
        self.table.setRowCount(len(self.history))
        for row, (rule, before, after) in enumerate(self.history):
            # Полный текст шага открывается по двойному щелчку.
            self.table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
            rule_item = QTableWidgetItem(str(rule))
            rule_item.setToolTip(labels[rule - 1])
            self.table.setItem(row, 1, rule_item)
            for column, text in enumerate((before, after), start=2):
                preview = repr(text[:120])
                if len(text) > 120:
                    preview += "…"
                self.table.setItem(row, column, QTableWidgetItem(preview))
        self.table.scrollToTop()

    def show_step(self, row, _column):
        rule, before, after = self.history[row]
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Шаг {row + 1}, правило {rule}")
        dialog.resize(640, 420)
        layout = QVBoxLayout(dialog)
        for name, text in (("До подстановки", before), ("После подстановки", after)):
            editor = QPlainTextEdit()
            editor.setReadOnly(True)
            editor.setPlainText(text)
            layout.addWidget(QLabel(name))
            layout.addWidget(editor)
        close_button = QPushButton("Закрыть")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button)
        dialog.exec()
        dialog.deleteLater()

    def open_text(self):
        path, _ = QFileDialog.getOpenFileName(self, "Открыть текст", "", "Текст (*.txt)")
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            QMessageBox.warning(self, "Не удалось открыть файл", "Выбери текстовый файл в кодировке UTF-8.")
        except OSError as error:
            QMessageBox.warning(self, "Не удалось открыть файл", str(error))
        else:
            self.text_edit.setPlainText(text)
            self.statusBar().showMessage(f"Открыт файл «{Path(path).name}».")

    def save_text(self):
        if self.result is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить результат", "результат.txt", "Текст (*.txt)")
        if not path:
            return
        if not Path(path).suffix:
            path += ".txt"
        file = QSaveFile(path)
        if file.open(QIODevice.OpenModeFlag.WriteOnly):
            file.write(self.result.encode("utf-8"))
            if file.commit():
                self.statusBar().showMessage(f"Результат сохранён в «{Path(path).name}».")
                return
        QMessageBox.warning(self, "Не удалось сохранить файл", file.errorString())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Windows")
    app.setPalette(app.style().standardPalette())
    app.setFont(QFont("Tahoma", 9))
    window = MarkovWindow()
    window.show()
    sys.exit(app.exec())
