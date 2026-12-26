"""主窗口：自定义无边框标题栏（设置 / 标题 / 最小化·最大化·关闭）、
转换器搜索框、引导菜单与底栏（退出 / 版本号）。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.appearance import AppearanceManager
from app.metadata import APP_NAME, VERSION_LABEL
from app.ui_loader import load_ui
from converters import get_converter, list_available_converters
from converters.loader import load_converter
from windows.convert_page import ConvertPage
from windows.settings_page import SettingsPage
from windows.version_dialog import VersionDialog
from windows.widgets import ConverterCard


class MainWindow(QMainWindow):
    def __init__(self, appearance: AppearanceManager, parent=None) -> None:
        super().__init__(parent)
        self._appearance = appearance
        # 采用自定义窗口：去掉系统标题栏，用顶栏作为自绘标题栏
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)

        # 载入静态界面：把 .ui 里的中央部件接管过来
        self._ui = load_ui("main_window.ui")
        central = self._ui.takeCentralWidget()
        self.setCentralWidget(central)
        self.resize(self._ui.size())
        self.setMinimumSize(self._ui.minimumSize())
        self.setWindowTitle(APP_NAME)

        self._bind_widgets()
        self._build_guide_menu()
        self._build_settings_page()
        self._build_convert_page()
        self._connect_signals()

    # ------------------------------------------------------------------ 初始化
    def _bind_widgets(self) -> None:
        self.topBar = self.findChild(QWidget, "topBar")
        self.titleLabel = self.findChild(QLabel, "titleLabel")
        self.settingsButton = self.findChild(QPushButton, "settingsButton")
        self.minimizeButton = self.findChild(QPushButton, "minimizeButton")
        self.maximizeButton = self.findChild(QPushButton, "maximizeButton")
        self.closeButton = self.findChild(QPushButton, "closeButton")
        self.versionButton = self.findChild(QPushButton, "versionButton")
        self.searchInput = self.findChild(QLineEdit, "searchInput")
        self.contentStack = self.findChild(QStackedWidget, "contentStack")
        self.guideContainer = self.findChild(QWidget, "guideContainer")

        self.titleLabel.setText(APP_NAME)
        # 标题文字不接管鼠标事件，保证整条顶栏都能拖动窗口
        self.titleLabel.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self.versionButton.setText(VERSION_LABEL)
        self.versionButton.setToolTip("查看版本与开发者信息")
        self.searchInput.setToolTip("输入名称搜索转换器")
        self.searchInput.setClearButtonEnabled(True)

        # 顶栏作为标题栏：按下空白处可拖动窗口，双击可最大化 / 还原
        self.topBar.installEventFilter(self)

    def _ordered_available(self) -> list:
        infos = list_available_converters()
        order = self._appearance.converter_order
        index = {cid: i for i, cid in enumerate(order)}
        return sorted(infos, key=lambda info: index.get(info.id, len(order)))

    def _build_guide_menu(self) -> None:
        self._guide_layout = QVBoxLayout(self.guideContainer)
        self._guide_layout.setContentsMargins(0, 0, 4, 0)
        self._guide_layout.setSpacing(12)
        self._populate_guide()

    def _populate_guide(self) -> None:
        layout = self._guide_layout
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        # 只显示真正可用的转换器：有几个就显示几个，顺序按设置里的顺序
        self._cards = []
        for info in self._ordered_available():
            card = ConverterCard(info)
            card.clicked.connect(self._on_converter_clicked)
            layout.addWidget(card)
            self._cards.append(card)

        self.emptyState = QLabel("没有匹配的转换器")
        self.emptyState.setObjectName("emptyState")
        self.emptyState.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.emptyState.hide()
        layout.addWidget(self.emptyState)
        layout.addStretch(1)

    def _rebuild_guide_menu(self) -> None:
        self._populate_guide()
        self._filter_converters(self.searchInput.text())

    def _build_settings_page(self) -> None:
        self.settingsPage = SettingsPage(self._appearance)
        self.settingsPage.backRequested.connect(self._show_main_page)
        self.settingsPage.statusMessage.connect(self._on_status_message)
        self.settingsPage.converterOrderChanged.connect(self._rebuild_guide_menu)
        self.settingsPage.controlEvent.connect(self._on_settings_control_event)
        self.contentStack.addWidget(self.settingsPage)

    def _build_convert_page(self) -> None:
        self.convertPage = ConvertPage()
        self.convertPage.backRequested.connect(self._show_main_page)
        self.convertPage.declarationChanged.connect(self._on_declaration_changed)
        # 转换页自带成功 / 失败弹窗，这里不再重复提示
        self.contentStack.addWidget(self.convertPage)

    def _on_declaration_changed(self, declaration) -> None:
        self.settingsPage.apply_declaration(declaration)

    def _on_settings_control_event(self, event) -> None:
        params = getattr(event, "params", {}) or {}
        converter_id = str(params.get("converter_id", ""))
        if not converter_id:
            return
        try:
            converter = load_converter(converter_id)
        except Exception:
            return
        handler = getattr(converter, "handle_control_event", None)
        if not callable(handler):
            return
        try:
            operations = handler(event)
        except Exception:
            operations = ()
        info = getattr(self.convertPage, "_info", None)
        if operations and info is not None and info.id == converter_id:
            self.convertPage._republish(operations)

    def _connect_signals(self) -> None:
        self.versionButton.clicked.connect(self._open_version_dialog)
        self.settingsButton.clicked.connect(self._toggle_settings)
        self.minimizeButton.clicked.connect(self.showMinimized)
        self.maximizeButton.clicked.connect(self._toggle_maximize)
        self.closeButton.clicked.connect(self.close)
        self.searchInput.textChanged.connect(self._filter_converters)

        self._quit_shortcut = QShortcut(QKeySequence("Ctrl+Q"), self)
        self._quit_shortcut.activated.connect(self.close)

        self._search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._search_shortcut.activated.connect(self._focus_search)

    # ------------------------------------------------------------- 标题栏 / 窗口
    def eventFilter(self, obj, event) -> bool:
        if obj is self.topBar:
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

    def _update_maximize_button(self) -> None:
        if self.isMaximized():
            self.maximizeButton.setText("❐")
            self.maximizeButton.setToolTip("还原")
        else:
            self.maximizeButton.setText("□")
            self.maximizeButton.setToolTip("最大化")

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self._update_maximize_button()
        super().changeEvent(event)

    # -------------------------------------------------------------------- 交互
    def _open_version_dialog(self) -> None:
        VersionDialog(self).exec()

    def _toggle_settings(self) -> None:
        current = self.contentStack.currentWidget()
        if current in (self.settingsPage, self.convertPage):
            self._show_main_page()
        else:
            self._show_settings_page()

    def _show_settings_page(self) -> None:
        self.settingsPage.reload()
        self.contentStack.setCurrentWidget(self.settingsPage)
        self._update_settings_button()

    def _show_main_page(self) -> None:
        if self.convertPage.is_running():
            QMessageBox.information(self, "正在转换", "转换仍在进行，请等待完成后再返回。")
            return
        self.contentStack.setCurrentIndex(0)
        self._update_settings_button()

    def _update_settings_button(self) -> None:
        current = self.contentStack.currentWidget()
        sub_page = current in (
            getattr(self, "settingsPage", None),
            getattr(self, "convertPage", None),
        )
        self.settingsButton.setText("返回" if sub_page else "设置")
        self.settingsButton.setToolTip("返回主界面" if sub_page else "打开设置")

    def _focus_search(self) -> None:
        self.searchInput.setFocus()
        self.searchInput.selectAll()

    def _filter_converters(self, text: str) -> None:
        query = text.strip().lower()
        visible = 0
        for card in self._cards:
            info = card.info
            fields = (info.name, info.id, info.source, info.target)
            matched = not query or any(query in field.lower() for field in fields)
            card.setVisible(matched)
            if matched:
                visible += 1
        self.emptyState.setVisible(visible == 0)

    def _on_status_message(self, text: str, tone: str = "info") -> None:
        # 不再显示状态栏；仅把错误以弹窗形式提示，避免静默失败
        if tone == "error":
            QMessageBox.warning(self, "提示", text)

    def _on_converter_clicked(self, converter_id: str) -> None:
        info = get_converter(converter_id)
        if info is None:
            return

        # 转换界面是主窗口内的一个页面（与设置页同级），不是独立弹窗
        self.convertPage.load_converter(info)
        self.contentStack.setCurrentWidget(self.convertPage)
        self._update_settings_button()
