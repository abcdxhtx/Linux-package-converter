"""版本号 / 关于对话框：无边框自定义标题栏弹窗，展示版本、开发者、邮箱等信息。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.metadata import (
    APP_NAME,
    COPYRIGHT,
    DESCRIPTION,
    DEVELOPER,
    DEVELOPER_EMAIL,
    TECH_STACK,
    VERSION_LABEL,
)


class VersionDialog(QDialog):
    """自定义标题栏的“关于”弹窗（删除了原来的“包”字 logo）。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(540, 480)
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

        # ---------------------------------------------------------- 标题栏
        self.titleBar = QWidget()
        self.titleBar.setObjectName("topBar")
        self.titleBar.setMinimumHeight(42)
        tb = QHBoxLayout(self.titleBar)
        tb.setContentsMargins(12, 6, 8, 6)
        tb.setSpacing(6)
        # 标题栏不显示名称，仅保留右侧窗口按钮
        tb.addStretch(1)
        self.minButton = QPushButton("—")
        self.minButton.setObjectName("minimizeButton")
        self.maxButton = QPushButton("□")
        self.maxButton.setObjectName("maximizeButton")
        self.closeTitleButton = QPushButton("✕")
        self.closeTitleButton.setObjectName("closeButton")
        for button, tip in (
            (self.minButton, "最小化"),
            (self.maxButton, "最大化"),
            (self.closeTitleButton, "关闭"),
        ):
            button.setFixedSize(36, 28)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tip)
            tb.addWidget(button)
        self.minButton.clicked.connect(self.showMinimized)
        self.maxButton.clicked.connect(self._toggle_maximize)
        self.closeTitleButton.clicked.connect(self.reject)
        self.titleBar.installEventFilter(self)
        frame_layout.addWidget(self.titleBar)

        # ---------------------------------------------------------- 内容
        body = QWidget()
        frame_layout.addWidget(body, 1)
        root = QVBoxLayout(body)
        root.setContentsMargins(28, 20, 28, 20)
        root.setSpacing(14)

        app_name = QLabel(APP_NAME)
        app_name.setObjectName("appNameLabel")
        app_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(app_name)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        badge_row.addStretch(1)
        version_badge = QLabel(VERSION_LABEL)
        version_badge.setObjectName("versionBadge")
        version_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge_row.addWidget(version_badge)
        badge_row.addStretch(1)
        root.addLayout(badge_row)

        separator = QFrame()
        separator.setObjectName("separator")
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Plain)
        root.addWidget(separator)

        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(10)
        rows = [
            ("infoKeyDev", "开发者", "devValue", DEVELOPER),
            ("infoKeyEmail", "开发者邮箱", "emailValue", DEVELOPER_EMAIL),
            ("infoKeyTech", "界面技术", "techValue", TECH_STACK),
        ]
        for row, (key_name, key_text, value_name, value_text) in enumerate(rows):
            key_label = QLabel(key_text)
            key_label.setObjectName(key_name)
            value_label = QLabel(value_text)
            value_label.setObjectName(value_name)
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            grid.addWidget(key_label, row, 0)
            grid.addWidget(value_label, row, 1)
        root.addLayout(grid)

        description = QLabel(DESCRIPTION)
        description.setObjectName("descriptionLabel")
        description.setWordWrap(True)
        root.addWidget(description)

        copyright_label = QLabel(COPYRIGHT)
        copyright_label.setObjectName("copyrightLabel")
        copyright_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(copyright_label)

        root.addStretch(1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self.closeButton = QPushButton("关闭")
        self.closeButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.closeButton.clicked.connect(self.accept)
        button_row.addWidget(self.closeButton)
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

    @property
    def widget(self) -> "VersionDialog":
        return self
