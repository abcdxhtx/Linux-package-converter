"""加载 Qt Designer 生成的 .ui 静态界面文件。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFile, QIODevice
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QWidget

UI_DIR = Path(__file__).resolve().parent.parent / "ui"


def load_ui(name: str) -> QWidget:
    """按文件名加载 ui/ 目录下的 .ui 文件（可带或不带 .ui 后缀）。"""
    if name.endswith(".ui"):
        name = name[: -len(".ui")]
    path = UI_DIR / f"{name}.ui"
    if not path.is_file():
        raise FileNotFoundError(f"找不到界面文件：{path}")

    loader = QUiLoader()
    qfile = QFile(str(path))
    if not qfile.open(QIODevice.OpenModeFlag.ReadOnly):
        raise RuntimeError(f"无法打开界面文件：{path}")

    try:
        widget = loader.load(qfile)
    finally:
        qfile.close()

    if widget is None:
        raise RuntimeError(f"解析界面文件失败：{path}\n{loader.errorString()}")

    widget.setProperty("uiFile", str(path))
    return widget
