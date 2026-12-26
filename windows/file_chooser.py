"""自定义文件选择对话框。

系统自带对话框无法在同一个窗口里既选文件又选文件夹，所以这里自己实现一个
文件浏览器：窗口顶部有一个「格式」下拉框，切换它即时决定当前是选文件夹还是
选文件（都在同一个窗口里完成，不再二次弹出系统对话框）。

- mode="open"：选一个已存在的源文件；
- mode="output"：按格式选位置——「文件夹」选目录，其余格式选/填文件名。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDir, QEvent, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileSystemModel,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from converters.base import FOLDER_FORMAT


class FileChooserDialog(QDialog):
    def __init__(
        self,
        parent=None,
        *,
        title: str,
        mode: str,
        formats: list[tuple[str, str]],
        current_path: str = "",
        start_dir: str = "",
        default_stem: str = "",
    ) -> None:
        super().__init__(parent)
        self._mode = mode  # "open" | "output"
        self._formats = list(formats) or [(FOLDER_FORMAT, "文件夹")]
        self._default_stem = default_stem or "output"
        self._result = ""

        current = Path(current_path).expanduser() if current_path.strip() else None
        is_file_like = current is not None and (
            current.is_file() or (not current.exists() and bool(current.suffix))
        )
        if is_file_like:
            self._current_dir = current.parent
            self._initial_file = current.name
        else:
            base = current if current is not None and current.is_dir() else Path(start_dir or Path.home())
            self._current_dir = base if base.is_dir() else Path.home()
            self._initial_file = ""

        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(640, 480)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        )

        # 外层容器（带边框）+ 顶部自定义标题栏
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.frame = QWidget()
        self.frame.setObjectName("chooserRoot")
        outer.addWidget(self.frame)
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(1, 1, 1, 1)
        frame_layout.setSpacing(0)

        # 自定义标题栏（与主窗口同风格：可拖动、双击最大化、最小化/最大化/关闭）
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

        body = QWidget()
        frame_layout.addWidget(body, 1)
        root = QVBoxLayout(body)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(10)

        # 格式（切换文件夹 / 文件就在这里）
        format_row = QHBoxLayout()
        format_row.addWidget(QLabel("格式"))
        self.formatCombo = QComboBox()
        for value, label in self._formats:
            self.formatCombo.addItem(label, value)
        format_row.addWidget(self.formatCombo, 1)
        root.addLayout(format_row)

        # 路径栏
        path_row = QHBoxLayout()
        self.upButton = QPushButton("上一级")
        self.pathEdit = QLineEdit(str(self._current_dir))
        path_row.addWidget(self.upButton)
        path_row.addWidget(self.pathEdit, 1)
        root.addLayout(path_row)

        # 文件系统视图
        self.model = QFileSystemModel(self)
        self.model.setRootPath(str(self._current_dir))
        self.listView = QListView()
        self.listView.setModel(self.model)
        self.listView.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.listView.setRootIndex(self.model.index(str(self._current_dir)))
        root.addWidget(self.listView, 1)

        # 文件名（仅“输出为文件”时显示）
        self.nameRow = QWidget()
        name_layout = QHBoxLayout(self.nameRow)
        name_layout.setContentsMargins(0, 0, 0, 0)
        name_layout.addWidget(QLabel("文件名"))
        self.nameEdit = QLineEdit(self._initial_file)
        name_layout.addWidget(self.nameEdit, 1)
        root.addWidget(self.nameRow)

        self.hintLabel = QLabel()
        self.hintLabel.setObjectName("appearanceHint")
        self.hintLabel.setWordWrap(True)
        root.addWidget(self.hintLabel)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.buttons.accepted.connect(self._on_accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        # 事件
        self.formatCombo.currentIndexChanged.connect(self._on_format_changed)
        self.upButton.clicked.connect(self._go_up)
        self.pathEdit.returnPressed.connect(self._on_path_entered)
        self.listView.doubleClicked.connect(self._on_double_click)
        self.model.directoryLoaded.connect(self._on_dir_loaded)

        self._on_format_changed()
        # 尝试预选当前文件
        if self._initial_file:
            index = self.model.index(str(self._current_dir / self._initial_file))
            if index.isValid():
                self.listView.setCurrentIndex(index)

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

    # ------------------------------------------------------------------ 状态
    def _current_format(self) -> str:
        return str(self.formatCombo.currentData() or "")

    def _is_folder(self) -> bool:
        return self._current_format() == FOLDER_FORMAT

    def _is_file_pick(self) -> bool:
        """当前是否要选/填一个文件（与是否文件夹相反）。"""
        return not self._is_folder()

    def _suggested_name(self) -> str:
        ext = self._current_format().lstrip(".")
        return f"{self._default_stem}.{ext}" if ext else self._default_stem

    # ---------------------------------------------------------------- 视图刷新
    def _apply_filter(self) -> None:
        fmt = self._current_format().lstrip(".")
        if self._is_folder():
            # 文件夹模式只显示目录
            self.model.setNameFilters([])
            self.model.setNameFilterDisables(False)
            filters = QDir.Filter.AllDirs | QDir.Filter.NoDotAndDotDot
        else:
            # 按所选格式过滤文件（目录始终可见）
            if fmt:
                self.model.setNameFilters([f"*.{fmt}"])
                self.model.setNameFilterDisables(False)
            else:
                self.model.setNameFilters([])
            filters = QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot
        self.model.setFilter(filters)
        self._refresh_root()

    def _refresh_root(self) -> None:
        self.model.setRootPath(str(self._current_dir))
        self.listView.setRootIndex(self.model.index(str(self._current_dir)))
        self.pathEdit.setText(str(self._current_dir))

    def _navigate(self, path: Path) -> None:
        if path.is_dir():
            self._current_dir = path
            self._refresh_root()

    def _on_dir_loaded(self, _path: str) -> None:
        self.listView.setRootIndex(self.model.index(str(self._current_dir)))

    def _on_format_changed(self, *_args) -> None:
        if self._mode == "open":
            self.nameRow.setVisible(False)
            if self._is_folder():
                self.hintLabel.setText("输入为「文件夹」：进入并选择作为输入的文件夹。")
            else:
                self.hintLabel.setText("选择一个源文件（切换上方格式可过滤类型）。")
        elif self._is_folder():
            self.nameRow.setVisible(False)
            # 切到文件夹时清掉文件名、位置只保留目录，避免残留旧文件名
            self.nameEdit.clear()
            self.pathEdit.setText(str(self._current_dir))
            self.hintLabel.setText("输出为「文件夹」：进入目标文件夹，或选中其子文件夹。")
        else:
            self.nameRow.setVisible(True)
            if not self.nameEdit.text().strip():
                self.nameEdit.setText(self._suggested_name())
            self.hintLabel.setText(
                f"输出为「{self._current_format()}」：选择位置并填写文件名。"
            )
        self._apply_filter()

    # ---------------------------------------------------------------- 交互
    def _go_up(self) -> None:
        parent = self._current_dir.parent
        if parent != self._current_dir:
            self._navigate(parent)

    def _on_path_entered(self) -> None:
        path = Path(self.pathEdit.text().strip()).expanduser()
        if path.is_dir():
            self._navigate(path)
        elif path.is_file():
            if self._mode == "open":
                self._current_dir = path.parent
                self._result = str(path)
                self.accept()
            else:
                self._current_dir = path.parent
                self._refresh_root()
                self.nameEdit.setText(path.name)

    def _on_double_click(self, index) -> None:
        path = Path(self.model.filePath(index))
        if path.is_dir():
            self._navigate(path)
            return
        if self._mode == "open":
            self._result = str(path)
            self.accept()
        else:
            self.nameEdit.setText(path.name)

    # ---------------------------------------------------------------- 校验
    def _on_accept(self) -> None:
        if self._mode == "open":
            if self._is_folder():
                index = self.listView.currentIndex()
                target = self._current_dir
                if index.isValid() and self.model.isDir(index):
                    target = Path(self.model.filePath(index))
                self._result = str(target)
                self.accept()
                return
            index = self.listView.currentIndex()
            if not index.isValid() or self.model.isDir(index):
                QMessageBox.warning(self, "请选择文件", "请选择一个源文件。")
                return
            path = Path(self.model.filePath(index))
            if not path.is_file():
                QMessageBox.warning(self, "文件无效", "请选择一个存在的文件。")
                return
            allowed = [f.lstrip(".") for f, _ in self._formats if f and f != FOLDER_FORMAT]
            if allowed and path.suffix.lower().lstrip(".") not in allowed:
                QMessageBox.warning(
                    self, "格式不符", "只接受：" + "、".join("." + a for a in allowed)
                )
                return
            self._result = str(path)
            self.accept()
            return

        if self._is_folder():
            index = self.listView.currentIndex()
            target = self._current_dir
            if index.isValid() and self.model.isDir(index):
                target = Path(self.model.filePath(index))
            self._result = str(target)
            self.accept()
            return

        # 输出为文件
        name = self.nameEdit.text().strip()
        if not name:
            QMessageBox.warning(self, "请填写文件名", "还没有填写输出文件名。")
            return
        target = Path(name).expanduser()
        if not target.is_absolute():
            target = self._current_dir / name
        if target.exists() and target.is_dir():
            QMessageBox.warning(self, "文件名无效", f"这是一个目录：\n{target}")
            return
        self._result = str(target)
        self.accept()

    # ---------------------------------------------------------------- 结果
    def selected_format(self) -> str:
        return self._current_format()

    def selected_path(self) -> str:
        return self._result
