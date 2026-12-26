"""自定义消息弹窗：无边框 + 自定义标题栏（替代系统 QMessageBox）。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class MessageDialog(QDialog):
    def __init__(self, parent=None, *, title: str = "", text: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(460, 260)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.frame = QWidget()
        self.frame.setObjectName("chooserRoot")
        outer.addWidget(self.frame)
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(1, 1, 1, 1)
        frame_layout.setSpacing(0)

        # 自定义标题栏（与主窗口 / 文件选择框同风格）
        self.titleBar = QWidget()
        self.titleBar.setObjectName("topBar")
        self.titleBar.setMinimumHeight(42)
        tb = QHBoxLayout(self.titleBar)
        tb.setContentsMargins(12, 6, 8, 6)
        tb.setSpacing(6)
        self.titleLabel = QLabel(title)
        self.titleLabel.setObjectName("titleLabel")
        self.titleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.titleLabel.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        tb.addWidget(self.titleLabel, 1)
        self.minButton = QPushButton("—")
        self.minButton.setObjectName("minimizeButton")
        self.maxButton = QPushButton("□")
        self.maxButton.setObjectName("maximizeButton")
        self.closeButton = QPushButton("✕")
        self.closeButton.setObjectName("closeButton")
        for button, tip in (
            (self.minButton, "最小化"),
            (self.maxButton, "最大化"),
            (self.closeButton, "关闭"),
        ):
            button.setFixedSize(36, 28)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tip)
            tb.addWidget(button)
        self.minButton.clicked.connect(self.showMinimized)
        self.maxButton.clicked.connect(self._toggle_maximize)
        self.closeButton.clicked.connect(self.reject)
        self.titleBar.installEventFilter(self)
        frame_layout.addWidget(self.titleBar)

        # 内容
        body = QWidget()
        frame_layout.addWidget(body, 1)
        root = QVBoxLayout(body)
        root.setContentsMargins(28, 20, 28, 18)
        root.setSpacing(12)

        self.messageLabel = QLabel(text)
        self.messageLabel.setObjectName("messageText")
        self.messageLabel.setWordWrap(True)
        self.messageLabel.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        root.addWidget(self.messageLabel, 1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.okButton = QPushButton("确定")
        self.okButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.okButton.setDefault(True)
        self.okButton.clicked.connect(self.accept)
        button_row.addWidget(self.okButton)
        root.addLayout(button_row)

    # ---------------------------------------------------------------- 标题栏
    def eventFilter(self, obj, event) -> bool:
        if obj is self.titleBar:
            etype = event.type()
            if (
                etype == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
            ):
                handle = self.windowHandle()
                if handle is not None:
                    handle.startSystemMove()
            elif (
                etype == QEvent.Type.MouseButtonDblClick
                and event.button() == Qt.MouseButton.LeftButton
            ):
                self._toggle_maximize()
                return True
        return super().eventFilter(obj, event)

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "maxButton"):
            if self.isMaximized():
                self.maxButton.setText("❐")
                self.maxButton.setToolTip("还原")
            else:
                self.maxButton.setText("□")
                self.maxButton.setToolTip("最大化")
        super().changeEvent(event)
