#!/usr/bin/env python3
"""软件包转换器 —— 程序入口。

界面：PySide6 + Qt Designer 静态 .ui 文件
逻辑：Python（windows/ 负责按键响应，app/ 负责主题与设置，converters/ 为转换引擎）
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app.appearance import AppearanceManager
from app.metadata import APP_NAME, APP_VERSION, ORGANIZATION
from app.settings_store import SettingsStore
from windows.main_window import MainWindow

ICON_PATH = PROJECT_ROOT / "assets" / "icon.svg"


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORGANIZATION)
    app.setStyle("Fusion")
    if ICON_PATH.is_file():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    appearance = AppearanceManager(app, SettingsStore())
    appearance.apply()

    window = MainWindow(appearance)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
