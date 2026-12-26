"""设置页：左侧分类侧边栏 + 右侧设置内容。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.appearance import AppearanceManager
from app.paths import CONVERTERS_IMPL_DIR, SETTINGS_FILE
from app.ui_loader import load_ui
from converters import list_available_converters
from converters.controls import ControlEvent
from converters.settings_store import ConverterSettings, available_groups
from converters.registry import resolve_settings_provider
from windows.settings_widgets import SettingRow, build_category_page


class SettingsPage(QWidget):
    backRequested = Signal()
    statusMessage = Signal(str, str)  # (文本, 语气 info/success/error)
    converterOrderChanged = Signal()  # 转换器顺序被调整
    controlEvent = Signal(object)  # 设置页控件响应，交给转换器处理

    def __init__(self, appearance: AppearanceManager, parent=None) -> None:
        super().__init__(parent)
        self._appearance = appearance
        self._loading = False

        self._converter_settings = ConverterSettings()
        self._dynamic_rows: list[SettingRow] = []
        self._dynamic_pages: dict[str, int] = {}
        self._declared_settings: dict[str, list] | None = None

        self._ui = load_ui("settings_page.ui")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._ui)

        self.categoryList = self._ui.findChild(QListWidget, "categoryList")
        self.settingsStack = self._ui.findChild(QStackedWidget, "settingsStack")
        self.settingsHeader = self._ui.findChild(QLabel, "settingsHeader")
        self.themeCombo = self._ui.findChild(QComboBox, "themeCombo")
        self.themeCombo.addItem("浅色", "light")
        self.themeCombo.addItem("深色", "dark")
        self.controlSizeSlider = self._ui.findChild(QSlider, "controlSizeSlider")
        self.sizeValueLabel = self._ui.findChild(QLabel, "sizeValueLabel")
        self.qssPathLabel = self._ui.findChild(QLabel, "qssPathLabel")
        self.qssPathLabel.setMaximumWidth(360)
        self.importQssButton = self._ui.findChild(QPushButton, "importQssButton")
        self.clearQssButton = self._ui.findChild(QPushButton, "clearQssButton")

        self._build_order_group()
        self._detach_outer_scroll()
        self._wrap_existing_pages()
        self._build_converter_info_page()
        self._build_directory_page()
        self._build_dynamic_categories()
        self.reload()
        self._connect()

        self._back_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._back_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._back_shortcut.activated.connect(self.backRequested.emit)

    # ------------------------------------------------------------ 滚动容器
    def _detach_outer_scroll(self) -> None:
        """去掉包住整个 settingsStack 的外层滚动区。

        每个分类页面改为自己的滚动区，滚动范围只由当前分类内容决定；
        外层不再统一滚动，避免不同分类共享同一个滚动位置。
        """
        scroll = self._ui.findChild(QScrollArea, "settingsScroll")
        if scroll is None:
            return
        parent = scroll.parentWidget()
        layout = parent.layout() if parent is not None else None
        if layout is None:
            return
        host = scroll.takeWidget()
        if host is None:
            return
        layout.replaceWidget(scroll, host)
        layout.setStretchFactor(host, 1)
        host.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        scroll.deleteLater()

    def _make_scroll_page(self, page: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setObjectName("settingsCategoryScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll.setWidget(page)
        return scroll

    def _wrap_existing_pages(self) -> None:
        for index in range(self.settingsStack.count()):
            page = self.settingsStack.widget(index)
            if isinstance(page, QScrollArea):
                continue
            self.settingsStack.removeWidget(page)
            self.settingsStack.insertWidget(index, self._make_scroll_page(page))

    def _reset_page_scroll(self, index: int) -> None:
        widget = self.settingsStack.widget(index)
        if isinstance(widget, QScrollArea):
            widget.verticalScrollBar().setValue(0)

    # ------------------------------------------------------------ 动态分类
    def _build_dynamic_categories(self) -> None:
        """把各转换器声明的设置按分类渲染成页面，并加进侧边栏。

        分类不存在就自动创建；「外观」始终排在第一位。
        """
        for category, entries in available_groups(self._declared_settings):
            self._add_dynamic_category(category, entries)

    def _add_dynamic_category(self, category: str, entries: list) -> int | None:
        if not entries or category in self._dynamic_pages:
            return self._dynamic_pages.get(category)
        page, rows = build_category_page(
            entries,
            self._converter_settings,
            on_changed=self._on_setting_changed,
            on_action=self._on_setting_action,
        )
        # 动态页插在「转换器」和「目录管理」之前，保持内置分类顺序稳定。
        insert_at = self.categoryList.count()
        for index in range(self.categoryList.count()):
            if self.categoryList.item(index).text() in ("转换器", "目录管理"):
                insert_at = index
                break
        index = self.settingsStack.insertWidget(insert_at, self._make_scroll_page(page))
        self._dynamic_pages[category] = index
        self._dynamic_rows.extend(rows)
        self.categoryList.insertItem(insert_at, category)
        self._sync_dynamic_pages()
        return index

    def _rebuild_dynamic_categories(self) -> None:
        """按最新的设置声明重建动态分类（转换器声明新控件时用）。"""
        current_text = ""
        item = self.categoryList.currentItem()
        if item is not None:
            current_text = item.text()
        for category in list(self._dynamic_pages):
            index = self._dynamic_pages.pop(category)
            widget = self.settingsStack.widget(index)
            if widget is not None:
                self.settingsStack.removeWidget(widget)
                widget.deleteLater()
            for row in list(self.categoryList.findItems(category, Qt.MatchFlag.MatchExactly)):
                self.categoryList.takeItem(self.categoryList.row(row))
        self._dynamic_rows = []
        for category, entries in available_groups(self._declared_settings):
            self._add_dynamic_category(category, entries)
        for row in range(self.categoryList.count()):
            if self.categoryList.item(row).text() == current_text:
                self.categoryList.setCurrentRow(row)
                self._on_category_changed(row)
                break

    def _sync_dynamic_pages(self) -> None:
        for category in list(self._dynamic_pages):
            for row in range(self.categoryList.count()):
                if self.categoryList.item(row).text() == category:
                    self._dynamic_pages[category] = row
                    break
            else:
                self._dynamic_pages.pop(category, None)

    def refresh_converters(self) -> None:
        """转换器刚加载并提交声明后，把新控件立即画到设置页。"""
        self._rebuild_dynamic_categories()

    def apply_declaration(self, declaration) -> None:
        if declaration is None:
            return
        settings = list(getattr(declaration, "setting_controls", ()) or ())
        converter_id = str(getattr(declaration, "converter_id", "") or "")
        if converter_id:
            self._declared_settings = dict(self._declared_settings or {})
            self._declared_settings[converter_id] = settings
        else:
            incoming: dict[str, list] = {}
            for spec in settings:
                resolved_id = self._converter_id_for_spec(spec)
                incoming.setdefault(resolved_id, []).append(spec)
            merged = dict(self._declared_settings or {})
            merged.update(incoming)
            self._declared_settings = merged
        self._rebuild_dynamic_categories()

    def _converter_id_for_spec(self, spec) -> str:
        for info in list_available_converters():
            try:
                resolved = resolve_settings_provider(info)
                provider = getattr(resolved, "settings_provider", None)
                if callable(provider) and any(item.key == spec.key for item in provider()):
                    return info.id
            except Exception:
                continue
        return next(iter(self._declared_settings or {}), "deb2arch")

    def _on_setting_changed(self, converter_id: str, key: str, value: object) -> None:
        self.statusMessage.emit(f"设置已保存：{key} = {value}", "success")
        self.controlEvent.emit(
            ControlEvent(
                id=key,
                event="value_changed",
                value=value,
                params={"converter_id": converter_id, "key": key, "source": "settings"},
            )
        )

    def _on_setting_action(
        self, converter_id: str, key: str, action: str, target: str
    ) -> None:
        self.controlEvent.emit(
            ControlEvent(
                id=key,
                event="clicked",
                value=action,
                params={
                    "converter_id": converter_id,
                    "key": key,
                    "action": action,
                    "target": target,
                    "source": "settings",
                },
            )
        )
        if action != "open_file":
            return
        path = Path(target).expanduser()
        if not path.is_file():
            self.statusMessage.emit(f"文件不存在：{path}", "error")
            return
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        self.statusMessage.emit(
            "已打开文件" if opened else "无法打开文件",
            "success" if opened else "error",
        )

    # ------------------------------------------------------------ 转换器顺序
    def _ordered_available(self) -> list:
        infos = list_available_converters()
        order = self._appearance.converter_order
        index = {cid: i for i, cid in enumerate(order)}
        return sorted(infos, key=lambda info: index.get(info.id, len(order)))

    def _build_order_group(self) -> None:
        page = self._ui.findChild(QWidget, "appearancePage")
        layout = page.layout() if page is not None else None
        if layout is None:
            return

        group = QGroupBox("转换器顺序")
        group_layout = QVBoxLayout(group)
        group_layout.setSpacing(10)

        hint = QLabel("调整转换器在主界面的显示顺序：可拖动条目，或用右侧按钮上移 / 下移。")
        hint.setObjectName("appearanceHint")
        hint.setWordWrap(True)
        group_layout.addWidget(hint)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.converterOrderList = QListWidget()
        self.converterOrderList.setMaximumHeight(170)
        self.converterOrderList.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        row.addWidget(self.converterOrderList, 1)

        buttons = QVBoxLayout()
        buttons.setSpacing(8)
        self.moveUpButton = QPushButton("上移")
        self.moveDownButton = QPushButton("下移")
        self.moveUpButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.moveDownButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.moveUpButton.clicked.connect(lambda: self._move_converter(-1))
        self.moveDownButton.clicked.connect(lambda: self._move_converter(1))
        buttons.addWidget(self.moveUpButton)
        buttons.addWidget(self.moveDownButton)
        buttons.addStretch(1)
        row.addLayout(buttons)

        group_layout.addLayout(row)
        layout.addWidget(group)

        self.converterOrderList.model().rowsMoved.connect(self._on_order_rows_moved)
        self._load_converter_order()

    def _load_converter_order(self) -> None:
        if not hasattr(self, "converterOrderList"):
            return
        self.converterOrderList.blockSignals(True)
        self.converterOrderList.clear()
        for info in self._ordered_available():
            item = QListWidgetItem(info.name)
            item.setData(Qt.ItemDataRole.UserRole, info.id)
            self.converterOrderList.addItem(item)
        self.converterOrderList.blockSignals(False)

    def _save_converter_order(self) -> None:
        count = self.converterOrderList.count()
        ids = [
            self.converterOrderList.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(count)
        ]
        self._appearance.set_converter_order([str(i) for i in ids])
        self.converterOrderChanged.emit()

    def _move_converter(self, delta: int) -> None:
        row = self.converterOrderList.currentRow()
        target = row + delta
        if row < 0 or target < 0 or target >= self.converterOrderList.count():
            return
        item = self.converterOrderList.takeItem(row)
        self.converterOrderList.insertItem(target, item)
        self.converterOrderList.setCurrentRow(target)
        self._save_converter_order()

    def _on_order_rows_moved(self, *_args) -> None:
        self._save_converter_order()

    # ------------------------------------------------------------ 转换器信息
    def _build_converter_info_page(self) -> None:
        page = QWidget()
        page.setObjectName("converterInfoPage")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)

        hint = QLabel("这里列出已接入的转换器及其信息（来自各自目录下的 converter.json）。")
        hint.setObjectName("appearanceHint")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        host = QWidget()
        host.setObjectName("converterInfoHost")
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(12)
        for info in list_available_converters():
            host_layout.addWidget(self._build_converter_info_group(info))
        host_layout.addStretch(1)
        outer.addWidget(host, 1)

        self.settingsStack.addWidget(self._make_scroll_page(page))
        self.categoryList.addItem("转换器")

    def _build_converter_info_group(self, info) -> QGroupBox:
        config = getattr(info, "config", None) or {}
        group = QGroupBox(info.name)
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(16, 12, 16, 12)
        group_layout.setSpacing(6)

        if info.description:
            desc = QLabel(info.description)
            desc.setObjectName("settingHint")
            desc.setWordWrap(True)
            group_layout.addWidget(desc)

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(4)
        fields = [
            ("版本", config.get("version")),
            ("发布日期", config.get("release_date")),
            ("开发者", config.get("developer")),
            ("开发者邮箱", config.get("developer_email")),
            ("官网", config.get("website")),
            ("许可证", config.get("license")),
        ]
        for label, value in fields:
            key_label = QLabel(label)
            key_label.setObjectName("settingHint")
            value_label = QLabel(str(value) if value else "—")
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(key_label, value_label)
        group_layout.addLayout(form)
        return group

    # ------------------------------------------------------------ 目录管理
    def _build_directory_page(self) -> None:
        page = QWidget()
        page.setObjectName("directoryPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        hint = QLabel("转换器与设置文件都保存在本机目录里，可在下面直接打开。")
        hint.setObjectName("appearanceHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        group = QGroupBox("位置")
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(16, 12, 16, 12)
        group_layout.setSpacing(10)

        self.openConvertersButton = QPushButton("打开转换器所在位置")
        self.openConvertersButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.openConvertersButton.clicked.connect(self._open_converters_dir)

        self.openSettingsFileButton = QPushButton("打开设置文件")
        self.openSettingsFileButton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.openSettingsFileButton.clicked.connect(self._open_settings_file)

        group_layout.addWidget(self.openConvertersButton)
        group_layout.addWidget(self.openSettingsFileButton)
        layout.addWidget(group)
        layout.addStretch(1)

        self.settingsStack.addWidget(self._make_scroll_page(page))
        self.categoryList.addItem("目录管理")

    def _open_converters_dir(self) -> None:
        CONVERTERS_IMPL_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(CONVERTERS_IMPL_DIR)))

    def _open_settings_file(self) -> None:
        if not SETTINGS_FILE.exists():
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text("{}\n", encoding="utf-8")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(SETTINGS_FILE)))

    # ---------------------------------------------------------------- 状态同步
    def reload(self) -> None:
        """按已保存的设置刷新控件状态（不触发信号）。"""
        self._loading = True
        try:
            theme = self._appearance.theme
            self.themeCombo.blockSignals(True)
            index = self.themeCombo.findData(theme)
            self.themeCombo.setCurrentIndex(max(0, index))
            self.themeCombo.blockSignals(False)
            self.controlSizeSlider.setValue(self._appearance.scale)
            current = max(0, self.categoryList.currentRow())
            self.categoryList.setCurrentRow(current)
            self.settingsStack.setCurrentIndex(current)
            self._reset_page_scroll(current)
            item = self.categoryList.item(current)
            self.settingsHeader.setText(item.text() if item is not None else "")
        finally:
            self._loading = False
        self._update_size_label()
        self._update_qss_label()

    def _update_size_label(self) -> None:
        self.sizeValueLabel.setText(f"当前：{self.controlSizeSlider.value()}%")

    def _update_qss_label(self) -> None:
        path = self._appearance.custom_qss_path
        if not path:
            text, tooltip = "未导入", ""
        else:
            file_path = Path(path)
            if file_path.is_file():
                text, tooltip = f"已启用：{file_path.name}", str(file_path)
            else:
                text, tooltip = f"文件不存在：{file_path.name}", str(file_path)
        self.qssPathLabel.setText(text)
        self.qssPathLabel.setToolTip(tooltip)
        self.clearQssButton.setEnabled(bool(path))

    # ------------------------------------------------------------------ 信号
    def _connect(self) -> None:
        self.categoryList.currentRowChanged.connect(self._on_category_changed)
        self.themeCombo.currentIndexChanged.connect(self._on_theme_changed)
        self.controlSizeSlider.valueChanged.connect(self._on_size_changed)
        self.importQssButton.clicked.connect(self._on_import_qss)
        self.clearQssButton.clicked.connect(self._on_clear_qss)

    def _on_category_changed(self, row: int) -> None:
        if row < 0:
            return
        # 侧边栏第 0 项固定是「外观」，其后依次是动态分类
        self.settingsStack.setCurrentIndex(row)
        self._reset_page_scroll(row)
        item = self.categoryList.item(row)
        if item is not None:
            self.settingsHeader.setText(item.text())

    def _on_theme_changed(self, index: int) -> None:
        if self._loading:
            return
        theme = self.themeCombo.itemData(index)
        if theme:
            self._appearance.apply(theme=theme)

    def _on_size_changed(self, value: int) -> None:
        self._update_size_label()
        if self._loading:
            return
        self._appearance.apply(scale=value)

    # -------------------------------------------------------------- 自定义 QSS
    def _on_import_qss(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入 QSS 样式表",
            str(Path.home()),
            "QSS 样式表 (*.qss);;所有文件 (*)",
        )
        if not path:
            return
        try:
            self._appearance.set_custom_qss(path)
        except (OSError, UnicodeError, ValueError) as exc:
            self.statusMessage.emit(f"QSS 导入失败：{exc}", "error")
            return
        self.reload()
        self.statusMessage.emit(f"已导入 QSS：{Path(path).name}", "success")

    def _on_clear_qss(self) -> None:
        if not self._appearance.has_custom_qss:
            self.statusMessage.emit("当前没有自定义 QSS", "info")
            return
        self._appearance.clear_custom_qss()
        self.reload()
        self.statusMessage.emit("已清除自定义 QSS", "success")
