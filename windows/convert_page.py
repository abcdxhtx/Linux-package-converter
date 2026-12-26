"""转换页：主窗口内的一个页面（与设置页同级），不是独立弹窗。

界面完全由本模块（UI 层）负责：读取 ui/convert_page.ui、绑定按钮、显示软件包信息。
转换器只提供纯逻辑（解析 / 转换），不碰任何界面代码。
日志默认不显示，点「查看日志」才打开独立窗口。
"""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QSlider,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui_loader import load_ui
from converters.base import (
    FOLDER_FORMAT,
    FOLDER_FORMAT_LABEL,
    PackageConverter,
    ProgressCallback,
    output_format_choices,
)
from converters.controls import (
    ControlEvent,
    ControlRepublish,
    ControlSession,
    ConverterDeclaration,
    PageControlSpec,
)
from converters.inspect import PackageInspection
from converters.loader import load_converter
from converters.registry import ConverterInfo
from windows.file_chooser import FileChooserDialog
from windows.log_window import LogWindow
from windows.message_dialog import MessageDialog


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


class InspectWorker(QThread):
    """后台解析源包信息，避免读大包时卡界面。"""

    finishedOk = Signal(object)
    failed = Signal(str)

    def __init__(self, converter: PackageConverter, source: Path, parent=None) -> None:
        super().__init__(parent)
        self._converter = converter
        self._source = source

    def run(self) -> None:
        try:
            if not hasattr(self._converter, "inspect"):
                self.failed.emit("当前转换器不支持读取信息")
                return
            result = self._converter.inspect(self._source)  # type: ignore[attr-defined]
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self.finishedOk.emit(result)


class ConversionWorker(QThread):
    """在后台线程执行转换，避免界面卡死。"""

    progressChanged = Signal(int, str)
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        converter: PackageConverter,
        source: Path,
        output_dir: Path,
        workdir: Path | None = None,
        options: dict | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._converter = converter
        self._source = source
        self._output_dir = output_dir
        self._workdir = workdir
        self._options = options or {}

    def run(self) -> None:
        callback: ProgressCallback = lambda percent, message: self.progressChanged.emit(
            percent, message
        )
        try:
            output = self._converter.convert(
                self._source,
                self._output_dir,
                callback,
                self._workdir,
                self._options,
            )
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return

        result = Path(output)
        # 「文件夹」由软件强制提供：若转换器只产出单个文件，就把它收进一个文件夹，
        # 保证无论转换器是否实现文件夹输出，选「文件夹」都能得到目录结果。
        if self._options.get("output_format") == FOLDER_FORMAT and result.is_file():
            folder = result.with_name(f"{result.stem}-folder")
            folder.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(result), str(folder / result.name))
                result = folder
            except OSError:
                pass
        self.succeeded.emit(str(result))


class ConvertPage(QWidget):
    """主窗口 contentStack 中的转换页。"""

    backRequested = Signal()
    statusMessage = Signal(str, str)
    controlEvent = Signal(object)
    declarationChanged = Signal(object)

    _PAGE_CONTROL_WIDGETS = {
        "source_choice": (
            "sourceEdit",
            "browseSourceButton",
            "inspectHint",
            "inspectFileCombo",
        ),
        "output_choice": ("outputEdit", "chooseOutputButton"),
        "package_information": ("infoGroup", "infoScroll"),
        "dependency_mapping": ("depGroup",),
        "conversion_progress": ("progressBar",),
        "conversion_actions": (
            "showLogButton",
            "openOutputButton",
            "startButton",
        ),
        "compression_level": ("levelLabel", "levelSlider", "levelValueLabel"),
    }

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._info: ConverterInfo | None = None
        self._worker: ConversionWorker | None = None
        self._inspect_worker: InspectWorker | None = None
        self._converter: PackageConverter | None = None
        self._last_output: Path | None = None
        self._running = False
        self._log_lines: list[str] = []
        self._log_window: LogWindow | None = None
        self._output_format: str = FOLDER_FORMAT
        self._output_path: str = ""
        self._output_auto: bool = True
        self._control_session = ControlSession()
        self._page_controls_loaded = False
        self._level_suffix = " 级"
        self._start_text = "开始转换"

        self._ui = load_ui("convert_page.ui")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._ui)

        self.titleLabel = self._ui.findChild(QLabel, "convertTitle")
        self.subtitleLabel = self._ui.findChild(QLabel, "convertSubtitle")
        self.sourceEdit = self._ui.findChild(QLineEdit, "sourceEdit")
        self.sourceEdit.setReadOnly(True)
        self.outputEdit = self._ui.findChild(QLineEdit, "outputEdit")
        self.browseSourceButton = self._ui.findChild(QPushButton, "browseSourceButton")
        self.chooseOutputButton = self._ui.findChild(QPushButton, "chooseOutputButton")
        self.inspectButton = self._ui.findChild(QPushButton, "inspectButton")
        self.inspectFileCombo = self._ui.findChild(QComboBox, "inspectFileCombo")
        self.inspectFileCombo.setPlaceholderText("选择要读取信息的文件")
        self.inspectFileCombo.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        self.inspectHint = self._ui.findChild(QLabel, "inspectHint")
        self.progressBar = self._ui.findChild(QProgressBar, "progressBar")
        self.depTable = self._ui.findChild(QTableWidget, "depTable")
        self.openOutputButton = self._ui.findChild(QPushButton, "openOutputButton")
        self.showLogButton = self._ui.findChild(QPushButton, "showLogButton")
        self.startButton = self._ui.findChild(QPushButton, "startButton")
        self.levelSlider = self._ui.findChild(QSlider, "levelSlider")
        self.levelValueLabel = self._ui.findChild(QLabel, "levelValueLabel")

        self._info_labels = {
            name: self._ui.findChild(QLabel, f"infoValue{name}")
            for name in ("Name", "Version", "Arch", "Size", "Author", "Email", "Homepage", "License")
        }
        self._setup_dep_table()
        self._apply_layout_stretch()
        self._connect()
        self._load_level()
        self._refresh_source_files(None)

    # ------------------------------------------------------------------ 控件协议
    def _widget_for_control(self, control_id: str) -> list[QWidget]:
        if control_id == "package_information":
            candidates = ["infoGroup", "infoScroll"]
        elif control_id == "conversion_actions":
            candidates = ["showLogButton", "openOutputButton", "startButton"]
        else:
            candidates = list(self._PAGE_CONTROL_WIDGETS.get(control_id, ()))
        widgets = [self._ui.findChild(QWidget, name) for name in candidates]
        return [widget for widget in widgets if widget is not None]

    def _set_page_control_visible(self, control_id: str, visible: bool) -> None:
        for widget in self._widget_for_control(control_id):
            widget.setVisible(visible)

    def _apply_control_spec(self, spec: PageControlSpec) -> None:
        widgets = self._widget_for_control(spec.id)
        if not widgets:
            return
        params = dict(spec.params)
        title = str(params.get("title") or spec.title or "")
        if spec.id == "source_choice":
            edit = self._ui.findChild(QLineEdit, "sourceEdit")
            button = self._ui.findChild(QPushButton, "browseSourceButton")
            combo = self._ui.findChild(QComboBox, "inspectFileCombo")
            hint = self._ui.findChild(QLabel, "inspectHint")
            if edit is not None and "path" in params:
                blocked = edit.blockSignals(True)
                path = str(params.get("path") or "")
                edit.setText(path)
                self._refresh_source_files(Path(path).expanduser() if path else None)
                edit.blockSignals(blocked)
            if edit is not None and "placeholder" in params:
                edit.setPlaceholderText(str(params["placeholder"]))
            if button is not None and "buttonText" in params:
                button.setText(str(params["buttonText"]))
            if hint is not None and "hint" in params:
                hint.setText(str(params["hint"]))
            if combo is not None and "comboVisible" in params:
                combo.setVisible(bool(params["comboVisible"]))
        elif spec.id == "output_choice":
            edit = self._ui.findChild(QLineEdit, "outputEdit")
            button = self._ui.findChild(QPushButton, "chooseOutputButton")
            if "format" in params:
                self._output_format = str(params.get("format") or FOLDER_FORMAT)
            if "path" in params:
                self._output_path = str(params.get("path") or "")
            if "autoName" in params:
                self._output_auto = bool(params["autoName"])
            if edit is not None:
                edit.setToolTip(self._output_path)
                edit.setText(
                    f"[{FOLDER_FORMAT_LABEL if self._output_format == FOLDER_FORMAT else self._output_format}] "
                    f"{self._output_path}" if self._output_path else ""
                )
            if button is not None and "buttonText" in params:
                button.setText(str(params["buttonText"]))
        elif spec.id == "package_information":
            group = self._ui.findChild(QGroupBox, "infoGroup")
            if group is not None:
                group.setTitle(title or "软件包信息")
            fields = params.get("fields")
            if fields is not None:
                self._apply_info_fields(fields)
            if "inspection" in params:
                self._render_inspection(params.get("inspection"))
        elif spec.id == "dependency_mapping":
            group = self._ui.findChild(QGroupBox, "depGroup")
            if group is not None:
                group.setTitle(title or "依赖映射关系")
            columns = params.get("columns")
            if isinstance(columns, (list, tuple)) and columns:
                self._setup_dep_table([str(column) for column in columns])
            if "dependencies" in params:
                self._render_dependencies(params.get("dependencies"))
        elif spec.id == "conversion_progress":
            if "percent" in params:
                try:
                    self.progressBar.setValue(
                        max(0, min(100, int(params["percent"])))
                    )
                except (TypeError, ValueError):
                    pass
            if "message" in params:
                self.progressBar.setFormat(f"%p%  ·  {params['message']}")
        elif spec.id == "conversion_actions":
            if "enabled" in params:
                self.startButton.setEnabled(bool(params["enabled"]))
            if "startText" in params:
                text = str(params["startText"])
                if text != "正在转换…":
                    self._start_text = text
                self.startButton.setText(text)
            if "outputPath" in params and params["outputPath"]:
                self._last_output = Path(str(params["outputPath"]))
                self.openOutputButton.setEnabled(True)
        elif spec.id == "compression_level":
            if "value" in params:
                try:
                    self._set_level_quietly(int(params["value"]))
                except (TypeError, ValueError):
                    pass
            if "minimum" in params:
                self.levelSlider.setMinimum(int(params["minimum"]))
            if "maximum" in params:
                self.levelSlider.setMaximum(int(params["maximum"]))
            if "suffix" in params:
                self._level_suffix = str(params["suffix"])
                self.levelValueLabel.setText(f"{self.levelSlider.value()}{self._level_suffix}")

    def _render_inspection(self, data: object) -> None:
        if data is None:
            return
        values = {
            "Name": getattr(data, "name", "") or "—",
            "Version": (
                f"{getattr(data, 'version', '')} → {getattr(data, 'target_version', '')}"
                if getattr(data, "target_version", "") and getattr(data, "target_version", "") != getattr(data, "version", "")
                else (getattr(data, "version", "") or "—")
            ),
            "Arch": (
                f"{getattr(data, 'arch', '')} → {getattr(data, 'target_arch', '')}"
                if getattr(data, "arch", "") and getattr(data, "target_arch", "") and getattr(data, "arch", "") != getattr(data, "target_arch", "")
                else (getattr(data, "arch", "") or "—")
            ),
            "Size": _human_size(getattr(data, "installed_size", 0)) if getattr(data, "installed_size", 0) else "—",
            "Author": getattr(data, "author", "") or "—",
            "Email": getattr(data, "author_email", "") or "—",
            "Homepage": getattr(data, "homepage", "") or "—",
            "License": getattr(data, "license", "") or "未知",
        }
        for key, text in values.items():
            label = self._info_labels.get(key)
            if label is not None:
                label.setText(text)
                label.setToolTip(text)

    def _render_dependencies(self, entries: object) -> None:
        if not isinstance(entries, (list, tuple)):
            return
        self.depTable.setRowCount(len(entries))
        for row, dep in enumerate(entries):
            if isinstance(dep, dict):
                values = [
                    dep.get("source", ""),
                    dep.get("target", ""),
                    dep.get("status", "已映射" if dep.get("mapped") else "未映射"),
                    dep.get("note", ""),
                ]
            else:
                values = [
                    getattr(dep, "source", ""),
                    getattr(dep, "target", ""),
                    getattr(dep, "status", ""),
                    getattr(dep, "note", ""),
                ]
            for column, value in enumerate(values[: self.depTable.columnCount()]):
                self.depTable.setItem(row, column, QTableWidgetItem(str(value)))

    def _apply_info_fields(self, fields: object) -> None:
        if not isinstance(fields, (list, tuple)):
            return
        names = [str(field) for field in fields]
        mapping = {
            "name": ("infoKeyName", "infoValueName"),
            "version": ("infoKeyVersion", "infoValueVersion"),
            "arch": ("infoKeyArch", "infoValueArch"),
            "size": ("infoKeySize", "infoValueSize"),
            "author": ("infoKeyAuthor", "infoValueAuthor"),
            "email": ("infoKeyEmail", "infoValueEmail"),
            "homepage": ("infoKeyHomepage", "infoValueHomepage"),
            "license": ("infoKeyLicense", "infoValueLicense"),
        }
        for key, widgets in mapping.items():
            visible = key in names
            for name in widgets:
                widget = self._ui.findChild(QWidget, name)
                if widget is not None:
                    widget.setVisible(visible)

    def _apply_declaration(self, declaration: ConverterDeclaration | None) -> None:
        self._control_session.load(declaration or ConverterDeclaration())
        self._page_controls_loaded = declaration is not None
        controls = declaration.page_controls if declaration is not None else ()
        visible_ids = {spec.id for spec in controls if spec.visible}
        for control_id in self._PAGE_CONTROL_WIDGETS:
            self._set_page_control_visible(control_id, control_id in visible_ids)
        for spec in controls:
            self._apply_control_spec(spec)
        self.declarationChanged.emit(declaration)

    def _republish(self, operations: object) -> None:
        if self._control_session.declaration is None:
            return
        for operation in operations or ():
            if not isinstance(operation, ControlRepublish):
                continue
            self._control_session.republish(operation)
            spec = self._control_session.page_controls.specs.get(operation.id)
            if spec is None:
                self._set_page_control_visible(operation.id, False)
                continue
            self._set_page_control_visible(spec.id, spec.visible)
            self._apply_control_spec(spec)

    def _emit_control_event(self, event: ControlEvent, republish: bool = True) -> None:
        """把控件响应交给转换器，并把转换器返回的重新发布操作应用到页面。"""
        self.controlEvent.emit(event)
        if not republish or self._control_session.declaration is None:
            return
        handler = getattr(self._converter, "handle_control_event", None)
        if callable(handler):
            try:
                operations = handler(event)
            except Exception:
                operations = ()
            self._republish(operations)

    def _apply_converter_controls(self, converter: PackageConverter | None) -> None:
        self._converter = converter
        declaration = None
        if converter is not None:
            getter = getattr(converter, "declaration", None)
            if callable(getter):
                try:
                    declaration = getter()
                except Exception:
                    declaration = None
        self._apply_declaration(declaration)

    def _apply_layout_stretch(self) -> None:
        """让依赖分组吃掉多余高度，信息分组保持紧凑。"""
        layout = self._ui.layout()
        if layout is None:
            return
        for index in range(layout.count()):
            widget = layout.itemAt(index).widget()
            if widget is None:
                continue
            if widget.objectName() == "infoScroll":
                layout.setStretch(index, 1)

    def _setup_dep_table(self, columns: list[str] | None = None) -> None:
        labels = columns or ["源依赖（Debian）", "目标依赖（Arch）", "状态", "说明"]
        self.depTable.setColumnCount(len(labels))
        self.depTable.setHorizontalHeaderLabels(labels)
        self.depTable.verticalHeader().setVisible(False)
        self.depTable.setShowGrid(False)
        header = self.depTable.horizontalHeader()
        header.setStretchLastSection(True)
        for column in range(max(0, len(labels) - 1)):
            header.setSectionResizeMode(column, header.ResizeMode.ResizeToContents)

    def _connect(self) -> None:
        self.browseSourceButton.clicked.connect(self._browse_source)
        self.chooseOutputButton.clicked.connect(self._choose_output)
        self.inspectButton.clicked.connect(self._inspect)
        self.inspectFileCombo.currentIndexChanged.connect(self._on_inspect_file_changed)
        self.startButton.clicked.connect(self._start)
        self.openOutputButton.clicked.connect(self._open_output)
        self.showLogButton.clicked.connect(self._show_log)
        self.sourceEdit.textChanged.connect(self._on_source_changed)
        self.levelSlider.valueChanged.connect(self._on_level_changed)

    def _load_level(self) -> None:
        """从转换器声明读取压缩等级参数；无声明时退回转换器接口/默认值。"""
        level = 3
        try:
            converter = self._converter or (load_converter(self._info.id) if self._info else None)
            getter = getattr(converter, "compression_level", None)
            if callable(getter):
                level = int(getter())
        except Exception:
            level = 3
        self._set_level_quietly(level)

    def _set_level_quietly(self, level: int) -> None:
        blocked = self.levelSlider.blockSignals(True)
        self.levelSlider.setValue(max(self.levelSlider.minimum(),
                                      min(self.levelSlider.maximum(), level)))
        self.levelSlider.blockSignals(blocked)
        self.levelValueLabel.setText(f"{self.levelSlider.value()}{self._level_suffix}")

    def _on_level_changed(self, value: int) -> None:
        self.levelValueLabel.setText(f"{value}{self._level_suffix}")
        self._emit_control_event(
            ControlEvent(
                id="compression_level",
                event="value_changed",
                value=value,
                params={
                    "value": value,
                    "minimum": self.levelSlider.minimum(),
                    "maximum": self.levelSlider.maximum(),
                    "suffix": self._level_suffix,
                },
            )
        )

    def load_converter(self, info: ConverterInfo) -> None:
        """切换到某个转换器：重置界面状态并填入该转换器的信息。"""
        self._info = info
        self._converter = None
        self.titleLabel.setText(info.name)
        self.subtitleLabel.setText("")
        self.subtitleLabel.setVisible(False)
        self.sourceEdit.clear()
        self._refresh_source_files(None)
        self._output_format = FOLDER_FORMAT
        self._output_path = ""
        self._output_auto = True
        self.outputEdit.clear()
        self.outputEdit.setToolTip("")
        self.sourceEdit.setPlaceholderText("选择源文件或文件夹")
        self.levelSlider.setMinimum(1)
        self.levelSlider.setMaximum(19)
        self._level_suffix = " 级"
        self._start_text = "开始转换"
        self._clear_inspection()
        self.progressBar.setValue(0)
        self.progressBar.setFormat("%p%")
        self.levelSlider.setEnabled(True)
        self.openOutputButton.setEnabled(False)
        self._last_output = None
        self._log_lines.clear()
        self._set_running(False)
        self._load_converter_contract()
        self._load_level()

    def _load_converter_contract(self) -> None:
        if self._info is None:
            self._apply_converter_controls(None)
            return
        try:
            converter = load_converter(self._info.id)
        except Exception:
            self._apply_converter_controls(None)
            return
        self._apply_converter_controls(converter)

    def _source_input(self) -> Path | None:
        text = self.sourceEdit.text().strip()
        if not text:
            return None
        return Path(text).expanduser()

    def _source_file(self) -> Path | None:
        """当前要读取 / 转换的源文件：文件源本身，或文件夹下拉里选中的文件。"""
        source = self._source_input()
        if source is None:
            return None
        if source.is_file():
            return source
        if source.is_dir():
            index = self.inspectFileCombo.currentIndex()
            data = self.inspectFileCombo.itemData(index) if index >= 0 else None
            candidate = Path(str(data)) if data else None
            if candidate is not None and candidate.is_file():
                return candidate
        return None

    def _source_path(self) -> Path | None:
        return self._source_file()

    def _accepted_source_extensions(self) -> list[str]:
        if self._info is None:
            return []
        return [
            fmt.lower().lstrip(".")
            for fmt in (self._info.source_formats or (self._info.source,))
            if fmt
        ]

    def _refresh_source_files(self, source: Path | None) -> None:
        """把源里可转换的文件装进「读取信息」的下拉列表（文件源只列它自己）。"""
        files: list[Path] = []
        accepted = self._accepted_source_extensions()
        if source is not None and source.is_dir():
            try:
                files = sorted(
                    (
                        entry
                        for entry in source.iterdir()
                        if entry.is_file()
                        and entry.suffix.lower().lstrip(".") in accepted
                    ),
                    key=lambda entry: entry.name.lower(),
                )
            except OSError:
                files = []
        elif source is not None and source.is_file():
            if source.suffix.lower().lstrip(".") in accepted:
                files = [source]

        combo = self.inspectFileCombo
        blocked = combo.blockSignals(True)
        combo.clear()
        for file in files:
            combo.addItem(file.name, str(file))
        if files:
            combo.setCurrentIndex(0)
        combo.blockSignals(blocked)

        longest = max(
            (combo.fontMetrics().horizontalAdvance(file.name) for file in files),
            default=0,
        )
        if longest:
            combo.view().setMinimumWidth(max(220, longest + 48))
        else:
            combo.view().setMinimumWidth(220)
        self._update_inspect_combo_tooltip()

        self.inspectButton.setVisible(False)
        self.inspectFileCombo.setVisible(True)
        if source is not None and source.is_dir() and files:
            self.inspectHint.setText(
                f"文件夹里有 {len(files)} 个可转换文件，选择要读取信息的一个"
            )
        elif source is not None and source.is_dir():
            self.inspectHint.setText("文件夹里没有找到可转换的文件")
        else:
            self.inspectHint.setText("读取源包的元数据与依赖映射，不会真正转换")

    def _apply_default_output_name(self, source_file: Path | None) -> None:
        source = self._source_input()
        is_folder = source is not None and source.is_dir()
        values = [value for value, _ in self._output_choices()]
        declared = [value for value in values if value != FOLDER_FORMAT]
        if source_file is not None:
            if not self._output_path or self._output_auto:
                if is_folder:
                    # 文件夹输入默认就按「文件夹」输出
                    self._output_format = FOLDER_FORMAT
                    self._output_path = str(source.parent / f"{source.name}-out")
                # 首次选定输入：优先默认到转换器声明的输出格式，并自动填输出文件名
                elif declared:
                    self._output_format = declared[0]
                    self._output_path = str(
                        source_file.parent / f"{source_file.stem}.{self._output_format}"
                    )
                else:
                    self._output_format = FOLDER_FORMAT
                self._output_auto = True
            elif self._output_format != FOLDER_FORMAT:
                # 已选过输出：保持输出目录，文件名跟随新源文件更新
                directory = Path(self._output_path).expanduser().parent
                self._output_path = str(
                    directory / f"{source_file.stem}.{self._output_format}"
                )
        elif self._output_format not in values:
            self._output_format = FOLDER_FORMAT

    def _output_choices(self) -> list[tuple[str, str]]:
        """当前可选的输出格式（含「文件夹」）：会向转换器询问。"""
        try:
            converter = self._converter or (load_converter(self._info.id) if self._info else None)
        except Exception:
            converter = None
        if converter is None:
            return [(FOLDER_FORMAT, FOLDER_FORMAT_LABEL)]
        return output_format_choices(converter, self._source_path())

    def _update_output_display(self) -> None:
        if self._output_path:
            label = FOLDER_FORMAT_LABEL if self._output_format == FOLDER_FORMAT else self._output_format
            self.outputEdit.setText(f"[{label}] {self._output_path}")
            self.outputEdit.setToolTip(self._output_path)
        else:
            self.outputEdit.clear()
            self.outputEdit.setToolTip("")

    # ------------------------------------------------------------------ 选择
    def _on_source_changed(self, _text: str) -> None:
        # 换了源文件，旧的预览信息就不再可信；可输出格式也可能变化
        self._clear_inspection()
        source = self._source_input()
        self._refresh_source_files(source)
        self._apply_default_output_name(self._source_file())
        self._update_output_display()
        self._emit_control_event(
            ControlEvent(
                id="source_choice",
                event="path_changed",
                value=self.sourceEdit.text().strip(),
                params={
                    "path": self.sourceEdit.text().strip(),
                    "placeholder": self.sourceEdit.placeholderText(),
                    "buttonText": self.browseSourceButton.text(),
                    "hint": self.inspectHint.text(),
                    "comboVisible": self.inspectFileCombo.isVisibleTo(self),
                    "format": self._output_format,
                    "outputPath": self._output_path,
                    "outputAuto": self._output_auto,
                },
            )
        )

    def _update_inspect_combo_tooltip(self) -> None:
        data = self.inspectFileCombo.currentData()
        self.inspectFileCombo.setToolTip(
            str(data) if data else "文件夹内有多个可转换的文件，选择要读取信息的那一个"
        )

    def _on_inspect_file_changed(self, _index: int) -> None:
        self._update_inspect_combo_tooltip()
        if self._source_file() is None:
            return
        self._clear_inspection()
        self._apply_default_output_name(self._source_file())
        self._update_output_display()
        self._emit_control_event(
            ControlEvent(
                id="source_choice",
                event="inspect_file_changed",
                value=str(self._source_file() or ""),
                params={
                    "path": self.sourceEdit.text().strip(),
                    "file": str(self._source_file() or ""),
                },
            )
        )
        self._inspect()

    def _browse_source(self) -> None:
        info = self._info
        formats = (
            [(fmt, f"{fmt} 文件") for fmt in (info.source_formats or (info.source,))]
            if info
            else []
        )
        # 输入源永远提供「文件夹」选项，与转换器是否声明无关
        if not any(value == FOLDER_FORMAT for value, _ in formats):
            formats.append((FOLDER_FORMAT, FOLDER_FORMAT_LABEL))
        dialog = FileChooserDialog(
            self,
            title="选择源文件 / 文件夹",
            mode="open",
            formats=formats,
            current_path=self.sourceEdit.text().strip(),
        )
        if not dialog.exec():
            return
        path = dialog.selected_path()
        if path:
            self.sourceEdit.setText(path)
            self._inspect()

    def _choose_output(self) -> None:
        """打开自定义文件选择框：在里面同时选择输出格式与位置（文件夹或文件）。"""
        if self._info is None:
            return
        choices = self._output_choices()
        if not any(value == self._output_format for value, _ in choices):
            self._output_format = FOLDER_FORMAT

        source = self._source_path()
        default_stem = source.stem if source else "output"
        if self._output_path:
            existing = Path(self._output_path).expanduser()
            start_dir = str(existing if existing.is_dir() else existing.parent)
        elif source is not None:
            start_dir = str(source.parent)
        else:
            start_dir = str(Path.home())

        dialog = FileChooserDialog(
            self,
            title="选择输出",
            mode="output",
            formats=choices,
            current_path=self._output_path,
            start_dir=start_dir,
            default_stem=default_stem,
        )
        index = dialog.formatCombo.findData(self._output_format)
        if index >= 0:
            dialog.formatCombo.setCurrentIndex(index)
        if not dialog.exec():
            return

        self._output_format = dialog.selected_format() or FOLDER_FORMAT
        self._output_path = dialog.selected_path()
        self._output_auto = False
        self._update_output_display()
        self._emit_control_event(
            ControlEvent(
                id="output_choice",
                event="output_changed",
                value={"format": self._output_format, "path": self._output_path},
                params={
                    "format": self._output_format,
                    "path": self._output_path,
                    "autoName": False,
                    "options": [value for value, _ in choices],
                },
            )
        )

    # ------------------------------------------------------------------ 读取信息
    def _clear_inspection(self) -> None:
        for label in self._info_labels.values():
            if label is not None:
                label.setText("—")
        self.depTable.setRowCount(0)
        self._emit_control_event(
            ControlEvent(
                id="package_information",
                event="cleared",
                value=None,
                params={"inspection": None, "dependencies": []},
            ),
            republish=False,
        )
        self._emit_control_event(
            ControlEvent(
                id="dependency_mapping",
                event="cleared",
                value=None,
                params={"dependencies": []},
            ),
            republish=False,
        )

    def _inspect(self) -> None:
        if self._info is None or self._running:
            return
        text = self.sourceEdit.text().strip()
        if not text:
            QMessageBox.warning(self, "请选择源文件", "先选择一个源软件包，再读取信息。")
            return
        source = Path(text).expanduser()
        if source.is_dir():
            # 文件夹源：读取下拉列表里选中的那个文件
            source = self._source_file()
            if source is None:
                return
        if not source.is_file():
            QMessageBox.warning(self, "源文件无效", f"文件不存在：\n{source}")
            return

        try:
            converter = self._converter or load_converter(self._info.id)
        except Exception as exc:
            QMessageBox.critical(self, "无法加载转换器", str(exc))
            return
        self._converter = converter

        self.inspectButton.setEnabled(False)
        self.inspectButton.setText("读取中…")
        worker = InspectWorker(converter, source, self)
        worker.finishedOk.connect(self._on_inspected)
        worker.failed.connect(self._on_inspect_failed)
        worker.finished.connect(self._on_inspect_finished)
        worker.finished.connect(worker.deleteLater)
        self._inspect_worker = worker
        worker.start()

    def _on_inspect_finished(self) -> None:
        self.inspectButton.setEnabled(True)
        self.inspectButton.setText("读取信息")
        self._inspect_worker = None

    def _on_inspect_failed(self, message: str) -> None:
        self.statusMessage.emit("读取信息失败", "error")
        self._append_log(f"读取信息失败：{message}")
        QMessageBox.critical(self, "读取信息失败", message)

    def _on_inspected(self, result: object) -> None:
        if not isinstance(result, PackageInspection):
            return
        self._fill_inspection(result)
        self.statusMessage.emit(f"已读取 {result.name} 的包信息", "success")

    def _fill_inspection(self, data: PackageInspection) -> None:
        values = {
            "Name": data.name or "—",
            "Version": (
                f"{data.version} → {data.target_version}"
                if data.target_version and data.target_version != data.version
                else (data.version or "—")
            ),
            "Arch": (
                f"{data.arch} → {data.target_arch}"
                if data.arch and data.target_arch and data.arch != data.target_arch
                else (data.arch or "—")
            ),
            "Size": _human_size(data.installed_size) if data.installed_size else "—",
            "Author": data.author or "—",
            "Email": data.author_email or "—",
            "Homepage": data.homepage or "—",
            "License": data.license or "未知",
        }
        for key, text in values.items():
            label = self._info_labels.get(key)
            if label is not None:
                label.setText(text)
                label.setToolTip(text)

        entries = list(data.dependencies) + list(data.optional_dependencies)
        self.depTable.setRowCount(len(entries))
        for row, dep in enumerate(entries):
            self.depTable.setItem(row, 0, QTableWidgetItem(dep.source))
            self.depTable.setItem(row, 1, QTableWidgetItem(dep.target))
            self.depTable.setItem(row, 2, QTableWidgetItem(dep.status))
            self.depTable.setItem(row, 3, QTableWidgetItem(dep.note))

        if data.unmapped_count:
            self.statusMessage.emit(
                f"{data.unmapped_count} 个依赖未映射，将按原名输出", "error"
            )
        entries = list(data.dependencies) + list(data.optional_dependencies)
        self._emit_control_event(
            ControlEvent(
                id="package_information",
                event="inspection_ready",
                value=data,
                params={
                    "inspection": data,
                    "fields": [
                        "name", "version", "arch", "size",
                        "author", "email", "homepage", "license",
                    ],
                },
            ),
            republish=False,
        )
        self._emit_control_event(
            ControlEvent(
                id="dependency_mapping",
                event="inspection_ready",
                value=entries,
                params={
                    "dependencies": [
                        {
                            "source": dep.source,
                            "target": dep.target,
                            "mapped": dep.mapped,
                            "status": dep.status,
                            "note": dep.note,
                        }
                        for dep in entries
                    ]
                },
            ),
            republish=False,
        )

    # ------------------------------------------------------------------ 转换
    def _start(self) -> None:
        if self._running or self._info is None:
            return

        source_text = self.sourceEdit.text().strip()
        source = Path(source_text).expanduser() if source_text else Path()

        if not source_text or not source.exists():
            QMessageBox.warning(self, "源文件无效", "请选择一个存在的源文件或文件夹。")
            return
        if source.is_dir():
            picked = self._source_file()
            if picked is None:
                QMessageBox.warning(
                    self, "没有可转换的文件", "这个文件夹里没有可转换的源文件。"
                )
                return
            source = picked
        # 是文件时才校验扩展名
        if source.is_file():
            accepted = [
                fmt.lower().lstrip(".")
                for fmt in (self._info.source_formats or (self._info.source,))
            ]
            if source.suffix.lower().lstrip(".") not in accepted:
                QMessageBox.warning(
                    self,
                    "源文件格式",
                    f"当前转换器只接受：{', '.join('.' + fmt for fmt in accepted)}",
                )
                return

        output_format = self._output_format
        if not self._output_path:
            QMessageBox.warning(self, "请选择输出", "先点击「选择…」设置输出格式与位置。")
            return
        chosen = Path(self._output_path).expanduser()

        if output_format == FOLDER_FORMAT:
            # 选中的目录作为容器，转换器在其中生成结果文件夹
            destination = chosen
            requested_output = ""
            try:
                destination.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                QMessageBox.warning(self, "输出目录无效", str(exc))
                return
        else:
            # 选中的文件即最终产物的目标路径，转换器写入其所在目录后改名为该文件
            destination = chosen.parent
            requested_output = str(chosen)
            try:
                destination.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                QMessageBox.warning(self, "输出目录无效", str(exc))
                return

        try:
            converter = self._converter or load_converter(self._info.id)
        except Exception as exc:
            QMessageBox.critical(self, "无法加载转换器", str(exc))
            return
        self._converter = converter

        self._log_lines.clear()
        self._append_log(f"转换器：{self._info.name}")
        self._append_log(f"源文件：{source}")
        self._append_log(f"输出位置：{chosen}")
        self._append_log(f"输出格式：{'文件夹' if output_format == FOLDER_FORMAT else output_format}")
        self._append_log(f"本次压缩等级：{self.levelSlider.value()}")
        self.progressBar.setValue(0)
        self.openOutputButton.setEnabled(False)
        self._set_running(True)
        self._emit_control_event(
            ControlEvent(
                id="conversion_actions",
                event="clicked",
                value="start",
                params={"enabled": False, "startText": "正在转换…"},
            )
        )
        self._update_progress_control(0, "准备开始", "running")

        # 临时解包放在输出目录旁边：与最终产物同盘，不会占用 /tmp 内存盘
        options = {
            "compression_level": self.levelSlider.value(),
            "output_format": output_format,
            "output_path": requested_output,
        }
        worker = ConversionWorker(
            converter, source, destination, destination, options, self
        )
        worker.progressChanged.connect(self._on_progress)
        worker.succeeded.connect(self._on_success)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_worker_finished)
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def _on_progress(self, percent: int, message: str) -> None:
        self.progressBar.setValue(max(0, min(100, percent)))
        self.progressBar.setFormat(f"%p%  ·  {message}")
        self._append_log(f"[{percent:3d}%] {message}")
        self._update_progress_control(percent, message, "running")

    def _update_progress_control(self, percent: int, message: str, state: str) -> None:
        if self._control_session.declaration is None:
            return
        spec = self._control_session.page_controls.specs.get("conversion_progress")
        if spec is None:
            return
        self._republish(
            (
                ControlRepublish.upsert(
                    "conversion_progress",
                    {
                        "visible": spec.visible,
                        "percent": max(0, min(100, int(percent))),
                        "message": message,
                        "state": state,
                    },
                ),
            )
        )

    def _on_success(self, output: str) -> None:
        self._last_output = Path(output)
        self.progressBar.setValue(100)
        self.progressBar.setFormat("%p%  ·  转换完成")
        self._append_log(f"转换完成：{output}")
        self.openOutputButton.setEnabled(True)
        self._update_progress_control(100, "转换完成", "done")
        self._emit_control_event(
            ControlEvent(
                id="conversion_actions",
                event="output_ready",
                value=output,
                params={"outputPath": output, "enabled": True},
            ),
            republish=False,
        )
        self.statusMessage.emit(f"转换完成 · {self._last_output.name}", "success")
        MessageDialog(self, title="转换完成", text=f"已生成：\n{output}").exec()

    def _on_failed(self, message: str) -> None:
        self.progressBar.setValue(0)
        self.progressBar.setFormat("%p%  ·  转换失败")
        self._append_log(f"转换失败：{message}")
        self._update_progress_control(0, "转换失败", "failed")
        self.statusMessage.emit("转换失败", "error")
        MessageDialog(self, title="转换失败", text=message).exec()

    def _on_worker_finished(self) -> None:
        self._running = False
        self._set_running(False)
        self._worker = None

    def _set_running(self, running: bool) -> None:
        self._running = running
        self.startButton.setEnabled(not running)
        self.browseSourceButton.setEnabled(not running)
        self.chooseOutputButton.setEnabled(not running)
        self.inspectButton.setEnabled(not running)
        self.inspectFileCombo.setEnabled(not running)
        self.levelSlider.setEnabled(not running)
        self.sourceEdit.setEnabled(not running)
        self.outputEdit.setEnabled(not running)
        self.startButton.setText("正在转换…" if running else self._start_text)

    # ------------------------------------------------------------------ 日志
    def _append_log(self, text: str) -> None:
        self._log_lines.append(text)
        if self._log_window is not None and self._log_window.isVisible():
            self._log_window.append(text)

    def _show_log(self) -> None:
        if self._log_window is None:
            self._log_window = LogWindow(self.window(), title="转换日志")
            self._log_window.set_lines(self._log_lines)
        else:
            self._log_window.set_lines(self._log_lines)
        self._log_window.show()
        self._log_window.raise_()
        self._log_window.activateWindow()

    def _open_output(self) -> None:
        if self._last_output is None:
            return
        directory = (
            self._last_output.parent if self._last_output.is_file() else self._last_output
        )
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def is_running(self) -> bool:
        return self._running
