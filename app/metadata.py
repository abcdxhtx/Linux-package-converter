"""应用元信息：从独立目录 ``app/info/info.json`` 读取。

软件的版本、开发者、邮箱、许可证等信息集中放在这个单独文件夹里，
需要修改时只改 ``app/info/info.json`` 即可，界面会自动同步。
"""

from __future__ import annotations

import json
from pathlib import Path

INFO_DIR = Path(__file__).resolve().parent / "info"
INFO_FILE = INFO_DIR / "info.json"

_DEFAULTS: dict[str, str] = {
    "app_name": "软件包转换器",
    "version": "0.5",
    "version_label": "V0.5 测试版",
    "organization": "sxhtxa",
    "developer": "github sxhtxa",
    "developer_email": "923900290@qq.com",
    "license": "MIT",
    "tech_stack": "PySide6 · Qt Widgets（.ui 静态界面）",
    "description": (
        "模块化的软件包格式转换工具。界面层与转换引擎完全分离，"
        "每个转换器都是独立模块，可按需安装、扩展或替换。"
    ),
    "copyright": "© 2026 github sxhtxa · MIT License",
}


def _load() -> dict[str, str]:
    data = dict(_DEFAULTS)
    try:
        raw = json.loads(INFO_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return data
    if isinstance(raw, dict):
        for key in _DEFAULTS:
            if key in raw and raw[key] is not None:
                data[key] = str(raw[key])
    return data


_data = _load()

APP_NAME = _data["app_name"]
APP_VERSION = _data["version"]
VERSION_LABEL = _data["version_label"]
ORGANIZATION = _data["organization"]
DEVELOPER = _data["developer"]
DEVELOPER_EMAIL = _data["developer_email"]
LICENSE = _data["license"]
TECH_STACK = _data["tech_stack"]
DESCRIPTION = _data["description"]
COPYRIGHT = _data["copyright"]
