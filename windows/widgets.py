"""主界面上的自定义控件：转换器卡片。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from converters import ConverterInfo


class ConverterCard(QFrame):
    """引导菜单中的单个转换器条目，整张卡片可点击。"""

    clicked = Signal(str)  # 参数为 converter id

    def __init__(self, info: ConverterInfo, parent=None) -> None:
        super().__init__(parent)
        self.info = info
        self.setObjectName("converterCard")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        root = QHBoxLayout(self)
        root.setContentsMargins(20, 16, 18, 16)
        root.setSpacing(16)

        text_col = QVBoxLayout()
        text_col.setSpacing(6)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)

        name_label = QLabel(info.name)
        name_label.setObjectName("cardName")

        title_row.addWidget(name_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)

        desc_label = QLabel(info.description)
        desc_label.setObjectName("cardDesc")
        desc_label.setWordWrap(True)

        text_col.addLayout(title_row)
        text_col.addWidget(desc_label)

        arrow_label = QLabel("›")
        arrow_label.setObjectName("cardArrow")
        arrow_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        arrow_label.setFixedWidth(28)

        root.addLayout(text_col, 1)
        root.addWidget(arrow_label)

        self.setToolTip(self._tooltip_text())

    def _tooltip_text(self) -> str:
        lines = [self.info.description]
        meta = getattr(self.info, "config", None) or {}
        for key, label in (
            ("version", "版本"),
            ("release_date", "发布日期"),
            ("developer", "开发者"),
            ("developer_email", "邮箱"),
            ("website", "官网"),
        ):
            value = meta.get(key)
            if value:
                lines.append(f"{label}：{value}")
        return "\n".join(lines)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit(self.info.id)
        super().mouseReleaseEvent(event)
