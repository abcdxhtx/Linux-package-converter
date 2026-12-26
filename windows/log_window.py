"""转换日志窗口：独立的非模态窗口，按需打开。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class LogWindow(QDialog):
    """显示转换日志的独立窗口；主窗口关闭时一并关闭。"""

    def __init__(self, parent: QWidget | None = None, title: str = "转换日志") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 520)
        self.setModal(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        self.textView = QPlainTextEdit(self)
        self.textView.setObjectName("logView")
        self.textView.setReadOnly(True)
        self.textView.setPlaceholderText("暂无日志")
        self.textView.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("JetBrains Mono")
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.textView.setFont(font)
        layout.addWidget(self.textView, 1)

        button_row = QHBoxLayout()
        button_row.setSpacing(10)

        self.clearButton = QPushButton("清空", self)
        self.clearButton.setObjectName("clearLogButton")
        self.clearButton.clicked.connect(self.textView.clear)

        self.copyButton = QPushButton("复制全部", self)
        self.copyButton.clicked.connect(self._copy_all)

        self.closeButton = QPushButton("关闭", self)
        self.closeButton.clicked.connect(self.close)

        button_row.addWidget(self.clearButton)
        button_row.addWidget(self.copyButton)
        button_row.addStretch(1)
        button_row.addWidget(self.closeButton)
        layout.addLayout(button_row)

    # ------------------------------------------------------------------ 接口
    def append(self, text: str) -> None:
        self.textView.appendPlainText(text)

    def set_lines(self, lines: list[str]) -> None:
        self.textView.setPlainText("\n".join(lines))
        self.textView.verticalScrollBar().setValue(
            self.textView.verticalScrollBar().maximum()
        )

    def text(self) -> str:
        return self.textView.toPlainText()

    def _copy_all(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.textView.toPlainText())

    def closeEvent(self, event) -> None:
        # 只隐藏，保留内容，下次打开还能看到
        self.hide()
        event.ignore()
