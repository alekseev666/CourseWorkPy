"""Стандартные окна Qt для истории, воспроизведения и журнала"""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
    QHeaderView, QLabel, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from ui.highlight import StepText


def editor_text(editor):
    """Возвращает текст редактора с сохранением неразрывных пробелов"""
    # toPlainText() превращает неразрывные пробелы в обычные
    return editor.document().toRawText().replace("\u2029", "\n")


def choose_run(parent, records, reasons):
    """Показывает историю запусков и возвращает номер выбранной записи"""
    dialog = QDialog(parent)
    dialog.setWindowTitle("История запусков")
    dialog.resize(780, 400)
    layout = QVBoxLayout(dialog)
    table = QTableWidget(len(records), 5)
    table.setHorizontalHeaderLabels(["№", "Время", "Схема", "Шагов", "Остановка"])
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.verticalHeader().hide()
    for row, (run_id, date, name, steps, reason) in enumerate(records):
        values = (run_id, date.astimezone().strftime("%d.%m.%Y %H:%M:%S"), name, steps, reasons[reason])
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(str(value)))
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
    table.selectRow(0)
    layout.addWidget(table)
    buttons = QDialogButtonBox()
    buttons.addButton("Открыть", QDialogButtonBox.ButtonRole.AcceptRole)
    buttons.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    table.cellDoubleClicked.connect(dialog.accept)
    layout.addWidget(buttons)
    run_id = records[table.currentRow()][0] if dialog.exec() == QDialog.DialogCode.Accepted else None
    dialog.deleteLater()
    return run_id


class StepDialog(QDialog):
    """Окно пошагового просмотра подстановок"""
    def __init__(self, parent, history, row):
        """Создаёт редакторы до и после замены и кнопки воспроизведения"""
        super().__init__(parent)
        self.history = history
        self.resize(640, 420)
        layout = QVBoxLayout(self)
        self.before = StepText(before=True)
        self.after = StepText(before=False)
        for title, editor in (("До подстановки", self.before), ("После подстановки", self.after)):
            layout.addWidget(QLabel(title))
            layout.addWidget(editor)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.back = QPushButton("Назад")
        self.play = QPushButton("Воспроизвести")
        self.forward = QPushButton("Вперёд")
        speed = QComboBox()
        for name, interval in (("0,5×", 1600), ("1×", 800), ("2×", 400)):
            speed.addItem(name, interval)
        speed.setCurrentIndex(1)
        speed.setAccessibleName("Скорость воспроизведения")
        close = QPushButton("Закрыть")
        for widget in (self.back, self.play, self.forward, speed, close):
            controls.addWidget(widget)
        self.timer = QTimer(self)
        self.timer.setInterval(speed.currentData())
        self.timer.timeout.connect(lambda: self.show_row(self.row + 1))
        self.back.clicked.connect(lambda: self.show_row(self.row - 1))
        self.forward.clicked.connect(lambda: self.show_row(self.row + 1))
        self.play.clicked.connect(self.toggle_play)
        speed.currentIndexChanged.connect(lambda: self.timer.setInterval(speed.currentData()))
        close.clicked.connect(self.accept)
        self.finished.connect(self.timer.stop)
        self.show_row(row)

    def show_row(self, row):
        """Показывает выбранный шаг и обновляет доступность кнопок"""
        self.row = row
        number, before, after = self.history[row]
        self.setWindowTitle(f"Шаг {row + 1} из {len(self.history)}, правило {number}")
        position, removed, added = self.history.changed_range(row)
        changed = removed != 0 or added != 0
        self.before.show_change(before, position, removed, changed)
        self.after.show_change(after, position, added, changed)
        last = row == len(self.history) - 1
        if last:
            self.timer.stop()
            self.play.setText("Воспроизвести")
        self.back.setEnabled(row > 0)
        self.forward.setEnabled(not last)
        self.play.setEnabled(len(self.history) > 1)

    def toggle_play(self):
        """Запускает или приостанавливает воспроизведение"""
        if self.timer.isActive():
            self.timer.stop()
            self.play.setText("Воспроизвести")
        else:
            if self.row == len(self.history) - 1:
                self.show_row(0)
            self.timer.start()
            self.play.setText("Пауза")


def show_log(parent, path):
    """Открывает журнал событий с фильтром по уровню"""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Журнал событий")
    dialog.resize(760, 420)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(str(path)))
    level = QComboBox()
    level.addItems(["Все уровни", "INFO", "WARNING", "ERROR"])
    layout.addWidget(level)
    view = QPlainTextEdit(readOnly=True)
    layout.addWidget(view)

    def refresh():
        """Перечитывает журнал с учётом выбранного уровня"""
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as error:
            view.setPlainText(f"Не удалось прочитать журнал. {error.strerror}")
            return
        if level.currentIndex():
            lines = [line for line in lines if f" | {level.currentText()} | " in line]
        view.setPlainText("\n".join(lines))
        view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())

    level.currentIndexChanged.connect(refresh)
    refresh()
    dialog.exec()
    dialog.deleteLater()
