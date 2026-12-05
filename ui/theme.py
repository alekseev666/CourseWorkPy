"""Цвета и оформление виджетов Qt"""

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette


STYLE = """
QWidget { color: #242d32; }
QMainWindow, QDialog { background: #f0f2f1; }
QMenuBar { background: #f0f2f1; padding: 3px 8px; border-bottom: 1px solid #d5dad8; }
QMenuBar::item { padding: 5px 10px; }
QMenuBar::item:selected, QMenu::item:selected { background: #dce8e4; color: #204e46; }
QMenu { background: #fafbf9; border: 1px solid #c9d1ce; padding: 4px; }
QMenu::item { padding: 6px 24px; }
QMenu::item:disabled { color: #89918f; }
QMenu::separator { height: 1px; background: #d5dad8; margin: 4px; }
QLabel#pageTitle { font-size: 23px; font-weight: 600; }
QLabel#pageHint, QLabel#hint { color: #566461; }
QLabel#fieldLabel { font-weight: 600; }
QGroupBox { background: #fafbf9; border: 1px solid #cdd5d1; border-radius: 5px;
            margin-top: 12px; padding-top: 8px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px;
                   background: #fafbf9; }
QPlainTextEdit, QTableView, QTableWidget, QGraphicsView {
    background: #fcfdfc; border: 1px solid #c8d1cd; border-radius: 3px;
    selection-background-color: #d8e9e3; selection-color: #213f37;
}
QPlainTextEdit { padding: 7px; }
QPlainTextEdit#rulesEditor[readOnly="true"] { background: #f4f6f4; }
QPlainTextEdit:focus, QTableView:focus, QComboBox:focus, QPushButton:focus, QToolButton:focus {
    border: 1px solid #38776a;
}
QPushButton, QToolButton { background: #fafbf9; border: 1px solid #bac7c1;
                          border-radius: 4px; padding: 6px 11px; min-height: 20px; }
QPushButton:hover, QToolButton:hover { background: #e6eeea; }
QPushButton:pressed, QToolButton:pressed { background: #d2e0d9; }
QPushButton:disabled, QToolButton:disabled { color: #8b9691; background: #eef1ef; border-color: #d5dcd8; }
QPushButton#runButton { background: #28685a; color: #fafbf9; border: 1px solid #28685a;
                        font-weight: 600; padding: 8px 18px; }
QPushButton#runButton:hover { background: #205849; }
QPushButton#runButton:pressed { background: #17473d; }
QPushButton#runButton:focus { border: 2px solid #153f36; padding: 7px 17px; }
QComboBox { min-height: 24px; padding: 3px 6px; }
QComboBox QAbstractItemView { background: #fcfdfc; selection-background-color: #d8e9e3;
                              selection-color: #213f37; }
QTabWidget::pane { border: 1px solid #c8d1cd; background: #fcfdfc; top: -1px; }
QTabBar::tab { background: transparent; padding: 8px 15px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { border-bottom-color: #28685a; color: #204e46; font-weight: 600; }
QTabBar::tab:hover:!selected { background: #e9eeeb; }
QHeaderView::section { background: #e8edea; padding: 6px; border: 0;
                        border-right: 1px solid #d3dad6; border-bottom: 1px solid #c8d1cd; font-weight: 600; }
QTableView, QTableWidget { gridline-color: #dbe1de; alternate-background-color: #f2f5f3; }
QSplitter::handle { background: #f0f2f1; }
QSplitter::handle:hover { background: #d1ded7; }
"""


def apply_theme(app):
    """Задаёт общий стиль окон и системные цвета Qt"""
    app.setStyle("Fusion")
    palette = QPalette()
    colors = {
        QPalette.ColorRole.Window: "#f0f2f1",
        QPalette.ColorRole.WindowText: "#242d32",
        QPalette.ColorRole.Base: "#fcfdfc",
        QPalette.ColorRole.AlternateBase: "#f2f5f3",
        QPalette.ColorRole.Text: "#242d32",
        QPalette.ColorRole.Button: "#fafbf9",
        QPalette.ColorRole.ButtonText: "#242d32",
        QPalette.ColorRole.Highlight: "#d8e9e3",
        QPalette.ColorRole.HighlightedText: "#213f37",
        QPalette.ColorRole.Midlight: "#d5ded9",
        QPalette.ColorRole.PlaceholderText: "#697671",
    }
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    font = QFont("Segoe UI" if "Segoe UI" in QFontDatabase.families() else "DejaVu Sans", 10)
    app.setFont(font)
    app.setStyleSheet(STYLE)


def editor_font():
    """Возвращает моноширинный шрифт для правил"""
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPointSize(10)
    return font
