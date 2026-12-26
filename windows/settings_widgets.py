"""按转换器声明动态生成设置界面。

设置页只认 SettingSpec，不认识任何具体转换器：
分类名来自 spec.category，分类不存在就自动创建。
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from converters.registry import ConverterInfo
from converters.settings_spec import SettingSpec
from converters.settings_store import ConverterSettings


class SettingRow(QWidget):
    """一行设置：标题 + 控件 + 说明，值变化时写回存储。"""

    valueChanged = Signal(str, str, object)  # (converter_id, key, value)
    actionTriggered = Signal(str, str, str, str)  # (converter_id, key, action, target)

    def __init__(
        self,
        info: ConverterInfo,
        spec: SettingSpec,
        store: ConverterSettings,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.info = info
        self.spec = spec
        self._store = store
        self._loading = True

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 3, 0, 3)
        outer.setSpacing(4)

        row = QHBoxLayout()
        row.setSpacing(12)

        if spec.widget != "button":
            title = QLabel(spec.title)
            title.setObjectName("settingTitle")
            title.setMinimumWidth(96)
            row.addWidget(title, 0, Qt.AlignmentFlag.AlignVCenter)

        self._control, self._value_label = self._build_control()
        row.addWidget(self._control, 1)
        if self._value_label is not None:
            row.addWidget(self._value_label, 0, Qt.AlignmentFlag.AlignVCenter)

        outer.addLayout(row)

        if spec.description:
            # 说明单独占一行并允许换行，避免被横向挤压或纵向截断
            hint = QLabel(spec.description)
            hint.setObjectName("settingHint")
            hint.setWordWrap(True)
            hint.setContentsMargins(0 if spec.widget == "button" else 108, 0, 0, 0)
            outer.addWidget(hint)

        self._load()
        self._loading = False

    # ------------------------------------------------------------------ 控件
    def _build_control(self) -> tuple[QWidget, QLabel | None]:
        spec = self.spec
        value_label: QLabel | None = None

        if spec.widget == "slider":
            control = QSlider(Qt.Orientation.Horizontal)
            control.setObjectName(f"slider_{spec.key}")
            control.setMinimum(spec.minimum)
            control.setMaximum(spec.maximum)
            control.setSingleStep(spec.step)
            control.setPageStep(max(spec.step, (spec.maximum - spec.minimum) // 10 or 1))
            control.valueChanged.connect(self._on_value_changed)
            value_label = QLabel()
            value_label.setObjectName("settingValue")
            value_label.setMinimumWidth(56)
            value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return control, value_label

        if spec.widget == "spinbox":
            control = QSpinBox()
            control.setObjectName(f"spin_{spec.key}")
            control.setMinimum(spec.minimum)
            control.setMaximum(spec.maximum)
            control.setSingleStep(spec.step)
            if spec.suffix:
                control.setSuffix(spec.suffix)
            control.valueChanged.connect(self._on_value_changed)
            return control, None

        if spec.widget == "combobox":
            control = QComboBox()
            control.setObjectName(f"combo_{spec.key}")
            for option in spec.options:
                control.addItem(option.label, option.value)
            control.currentIndexChanged.connect(self._on_value_changed)
            return control, None

        if spec.widget == "checkbox":
            control = QCheckBox()
            control.setObjectName(f"check_{spec.key}")
            control.toggled.connect(self._on_value_changed)
            return control, None

        if spec.widget == "button":
            control = QPushButton(spec.title)
            control.setObjectName(f"button_{spec.key}")
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.clicked.connect(self._on_button_clicked)
            return control, None

        control = QLineEdit()
        control.setObjectName(f"edit_{spec.key}")
        control.textChanged.connect(self._on_value_changed)
        return control, None

    # ------------------------------------------------------------------ 读写
    def _load(self) -> None:
        value = self._store.get(self.info.id, self.spec)
        self._apply_to_control(value)

    def _apply_to_control(self, value: Any) -> None:
        spec = self.spec
        if spec.widget == "button":
            return
        if spec.widget == "slider":
            self._control.setValue(int(value))
            self._refresh_value_label()
        elif spec.widget == "spinbox":
            self._control.setValue(int(value))
        elif spec.widget == "combobox":
            index = self._control.findData(value)
            self._control.setCurrentIndex(max(0, index))
        elif spec.widget == "checkbox":
            self._control.setChecked(bool(value))
        else:
            self._control.setText(str(value))

    def _refresh_value_label(self) -> None:
        if self._value_label is None:
            return
        self._value_label.setText(f"{self._control.value()}{self.spec.suffix or ''}")

    def _on_value_changed(self, *_args) -> None:
        if self._loading:
            return
        value = self.current_value()
        self._store.set(self.info.id, self.spec.key, value)
        if self._value_label is not None:
            self._refresh_value_label()
        self.valueChanged.emit(self.info.id, self.spec.key, value)

    def _on_button_clicked(self) -> None:
        self.actionTriggered.emit(
            self.info.id,
            self.spec.key,
            self.spec.action,
            self.spec.target,
        )

    def current_value(self) -> Any:
        spec = self.spec
        if spec.widget == "button":
            return ""
        if spec.widget in ("slider", "spinbox"):
            return spec.coerce(self._control.value())
        if spec.widget == "combobox":
            data = self._control.currentData()
            return spec.coerce(data)
        if spec.widget == "checkbox":
            return bool(self._control.isChecked())
        return str(self._control.text())

    def reset_to_default(self) -> None:
        if self.spec.widget == "button":
            return
        self._store.reset(self.info.id, self.spec)
        self._loading = True
        self._apply_to_control(self.spec.default)
        self._loading = False


def build_category_page(
    entries: list[tuple[ConverterInfo, list[SettingSpec]]],
    store: ConverterSettings,
    on_changed=None,
    on_action=None,
) -> tuple[QWidget, list[SettingRow]]:
    """为一个分类生成页面：每个转换器一个分组框，组内是它的设置项。"""
    page = QWidget()
    page.setObjectName("dynamicSettingsPage")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(14)

    rows: list[SettingRow] = []

    for info, specs in entries:
        group = QGroupBox(info.name)
        group.setObjectName("converterSettingGroup")
        group.setSizePolicy(
            group.sizePolicy().horizontalPolicy(),
            group.sizePolicy().Policy.Maximum,
        )
        form = QVBoxLayout(group)
        form.setContentsMargins(16, 12, 16, 12)
        form.setSpacing(6)

        header = QLabel(f"{info.source} → {info.target}")
        header.setObjectName("settingGroupHeader")
        form.addWidget(header)

        for spec in specs:
            row = SettingRow(info, spec, store, group)
            if on_changed is not None:
                row.valueChanged.connect(on_changed)
            if on_action is not None:
                row.actionTriggered.connect(on_action)
            form.addWidget(row)
            rows.append(row)

        layout.addWidget(group)

    layout.addStretch(1)
    return page, rows
