from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPointF, Qt
from PySide6.QtGui import QPalette, QTextLayout
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from ui.highlight import change_format, qt_length


class StepTable(QAbstractTableModel):
    """Qt запрашивает содержимое ячеек по мере прокрутки"""

    titles = ["Шаг", "Правило", "До подстановки", "После подстановки"]

    def __init__(self):
        """Создаёт пустую модель таблицы"""
        super().__init__()
        self.history = []
        self.labels = []

    def set_steps(self, history, labels):
        """Заменяет историю и подписи правил в модели"""
        self.beginResetModel()
        self.history = history
        self.labels = labels
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        """Возвращает число шагов для корневой таблицы"""
        if parent.isValid():
            return 0
        return len(self.history)

    def columnCount(self, parent=QModelIndex()):
        """Возвращает число столбцов таблицы"""
        if parent.isValid():
            return 0
        return len(self.titles)

    def headerData(self, section, orientation, role):
        """Возвращает заголовок столбца"""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.titles[section]

    def data(self, index, role):
        """Возвращает значение или подсказку для ячейки"""
        if not index.isValid():
            return None
        row = index.row()
        column = index.column()
        if role == Qt.ItemDataRole.ToolTipRole and column == 1:
            return self.labels[self.history.numbers[row] - 1]
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if column == 0:
            return row + 1
        if column == 1:
            return self.history.numbers[row]
        return "".join(self.preview(row, column))

    def preview(self, row, column):
        """Готовит короткий текст до, внутри и после изменения"""
        _, before, after = self.history[row]
        start, removed, added = self.history.changed_range(row)
        text, length = (before, removed) if column == 2 else (after, added)
        end = start + length
        # В длинной строке показываем окрестность текущей замены
        left = repr(text[max(0, start - 32):start])[1:-1]
        middle = repr(text[start:min(end, start + 64)])[1:-1]
        right = repr(text[end:end + 32])[1:-1]
        if start > 32:
            left = "…" + left
        if length > 64:
            middle += "…"
        if not length and (removed or added):
            middle = "|"
        if end + 32 < len(text):
            right += "…"
        return left, middle, right


class StepDelegate(QStyledItemDelegate):
    """Рисует цветной фрагмент внутри видимой ячейки таблицы"""

    def paint(self, painter, option, index):
        """Рисует ячейку с подсветкой заменённого фрагмента"""
        cell = QStyleOptionViewItem(option)
        self.initStyleOption(cell, index)
        cell.text = ""
        style = cell.widget.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, cell, painter, cell.widget)
        area = cell.rect.adjusted(4, 0, -4, 0)
        left, middle, right = index.model().preview(index.row(), index.column())
        if cell.fontMetrics.horizontalAdvance(left + middle) > area.width():
            left = cell.fontMetrics.elidedText(left, Qt.TextElideMode.ElideLeft, area.width() // 3)

        layout = QTextLayout(left + middle + right, cell.font)
        highlight = QTextLayout.FormatRange()
        highlight.start = qt_length(left)
        highlight.length = qt_length(middle)
        highlight.format = change_format(index.column() == 2)
        layout.setFormats([highlight])
        layout.beginLayout()
        line = layout.createLine()
        layout.endLayout()
        selected = cell.state & QStyle.StateFlag.State_Selected
        role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        painter.save()
        painter.setClipRect(area, Qt.ClipOperation.IntersectClip)
        painter.setPen(cell.palette.color(role))
        y = area.top() + (area.height() - line.height()) / 2
        layout.draw(painter, QPointF(area.left(), y))
        painter.restore()
