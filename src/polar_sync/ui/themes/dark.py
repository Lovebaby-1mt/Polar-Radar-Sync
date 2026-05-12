"""Catppuccin Mocha dark theme for PyQt6."""

from PyQt6.QtGui import QColor, QPalette

# Catppuccin Mocha palette
_COLORS = {
    "base": "#1E1E2E",
    "mantle": "#181825",
    "crust": "#11111B",
    "surface0": "#313244",
    "surface1": "#45475A",
    "surface2": "#585B70",
    "overlay0": "#6C7086",
    "text": "#CDD6F4",
    "subtext0": "#A6ADC8",
    "red": "#F38BA8",
    "green": "#A6E3A1",
    "yellow": "#F9E2AF",
    "blue": "#89B4FA",
    "purple": "#CBA6F7",
}


def apply_dark_theme(app) -> None:
    """Apply Catppuccin Mocha dark theme to a QApplication."""
    palette = QPalette()

    c = {k: QColor(v) for k, v in _COLORS.items()}

    palette.setColor(QPalette.ColorRole.Window, c["base"])
    palette.setColor(QPalette.ColorRole.WindowText, c["text"])
    palette.setColor(QPalette.ColorRole.Base, c["mantle"])
    palette.setColor(QPalette.ColorRole.AlternateBase, c["surface0"])
    palette.setColor(QPalette.ColorRole.ToolTipBase, c["surface0"])
    palette.setColor(QPalette.ColorRole.ToolTipText, c["text"])
    palette.setColor(QPalette.ColorRole.Text, c["text"])
    palette.setColor(QPalette.ColorRole.Button, c["surface0"])
    palette.setColor(QPalette.ColorRole.ButtonText, c["text"])
    palette.setColor(QPalette.ColorRole.BrightText, c["red"])
    palette.setColor(QPalette.ColorRole.Link, c["blue"])
    palette.setColor(QPalette.ColorRole.Highlight, c["blue"])
    palette.setColor(QPalette.ColorRole.HighlightedText, c["crust"])

    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, c["overlay0"])
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, c["overlay0"])

    app.setPalette(palette)
    app.setStyleSheet(f"""
        QWidget {{ background-color: {_COLORS["base"]}; color: {_COLORS["text"]}; }}
        QGroupBox {{
            border: 1px solid {_COLORS["surface1"]};
            border-radius: 6px;
            margin-top: 12px;
            padding-top: 12px;
            font-weight: bold;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 6px;
            color: {_COLORS["blue"]};
        }}
        QPushButton {{
            background-color: {_COLORS["surface0"]};
            border: 1px solid {_COLORS["surface1"]};
            border-radius: 4px;
            padding: 6px 14px;
            min-height: 28px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {_COLORS["surface1"]};
        }}
        QPushButton:pressed {{
            background-color: {_COLORS["surface2"]};
        }}
        QPushButton:disabled {{
            color: {_COLORS["overlay0"]};
        }}
        QTextEdit {{
            background-color: {_COLORS["crust"]};
            border: 1px solid {_COLORS["surface0"]};
            border-radius: 4px;
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 12px;
        }}
        QLabel {{
            color: {_COLORS["text"]};
        }}
        QSplitter::handle {{
            background-color: {_COLORS["surface1"]};
            width: 2px;
        }}
        QScrollBar:vertical {{
            background-color: {_COLORS["mantle"]};
            width: 10px;
            border: none;
        }}
        QScrollBar::handle:vertical {{
            background-color: {_COLORS["surface1"]};
            min-height: 30px;
            border-radius: 4px;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
        }}
    """)
