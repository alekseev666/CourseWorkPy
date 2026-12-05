from PySide6.QtGui import QColor, QPainter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit


def change_format(before):
    """Выбирает цвет удалённого или вставленного фрагмента"""
    style = QTextCharFormat()
    if before:
        style.setBackground(QColor("#ffd5be"))
        style.setForeground(QColor("#66270c"))
    else:
        style.setBackground(QColor("#b8edcb"))
        style.setForeground(QColor("#144428"))
    return style


def qt_length(text):
    """Возвращает длину строки в единицах UTF-16 для курсора Qt"""
    # Qt считает позиции в единицах UTF-16, эмодзи может занимать две позиции
    return len(text.encode("utf-16-le")) // 2


class StepText(QPlainTextEdit):
    """Редактор с подсветкой изменённого участка текста"""
    def __init__(self, before):
        """Настраивает цвет подсветки и маркер пустой замены"""
        super().__init__(readOnly=True)
        self.style_change = change_format(before)
        self.marker = None

    def show_change(self, text, position, length, changed):
        """Показывает текст и выделяет участок текущей замены"""
        self.marker = None
        self.setPlainText(text)
        cursor = self.textCursor()
        # Qt сводит CRLF к одному переводу строки
        start = qt_length(text[:position].replace("\r\n", "\n"))
        end = qt_length(text[:position + length].replace("\r\n", "\n"))
        cursor.setPosition(start)
        self.setTextCursor(cursor)
        self.centerCursor()
        selections = []
        if changed and end > start:
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format = self.style_change
            selections.append(selection)
        elif changed:
            self.marker = cursor
        self.setExtraSelections(selections)
        self.viewport().update()

    def paintEvent(self, event):
        """Рисует маркер, если изменённый участок пуст"""
        super().paintEvent(event)
        if self.marker is not None:
            # У пустой замены нет букв, поэтому рисуем черту на её месте
            rect = self.cursorRect(self.marker)
            rect.setWidth(3)
            painter = QPainter(self.viewport())
            painter.fillRect(rect, self.style_change.background())
            rect.setWidth(1)
            painter.fillRect(rect, self.style_change.foreground())
            painter.end()
