"""外观管理：内置主题、无级缩放，以及用户导入的 QSS 样式表。

自定义样式表使用 Qt 官方的样式表写法（`QWidget { color: ... }` 这类规则），
以 `.qss` 文件保存，导入后追加在内置样式之后，因此可以覆盖内置规则。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.settings_store import SettingsStore
from app.theme import (
    SCALE_DEFAULT,
    apply_appearance,
    normalize_scale,
    normalize_theme,
)

THEME_KEY = "appearance/theme"
SCALE_KEY = "appearance/ui_scale"
LEGACY_SIZE_KEY = "appearance/control_size"
QSS_PATH_KEY = "appearance/custom_qss"
CONVERTER_ORDER_KEY = "converters/order"
# 旧版曾支持 qt-material XML 主题，读取时忽略该键即可
_OBSOLETE_MATERIAL_KEY = "appearance/material_theme"

# 旧版三档设置到百分比的迁移映射
_LEGACY_SIZE_SCALE = {"small": 85, "normal": 100, "large": 125}

QSS_SUFFIX = ".qss"


def _read_stylesheet(path: Path) -> str:
    """读取 QSS 文本：兼容 UTF-8 / UTF-8 BOM / GBK（GB18030）。"""
    data = path.read_bytes()
    if not data.strip():
        raise ValueError("样式表内容为空")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别文本编码，请将样式表保存为 UTF-8 文本")


class AppearanceManager:
    def __init__(self, app: QApplication, store: SettingsStore) -> None:
        self._app = app
        self._store = store

    # ------------------------------------------------------------ 已保存设置
    @property
    def theme(self) -> str:
        return normalize_theme(self._store.get(THEME_KEY, "light"))

    @property
    def scale(self) -> int:
        """控件缩放百分比（70~160），兼容旧版 small / normal / large 设置。"""
        raw = self._store.get(SCALE_KEY, "")
        if raw:
            try:
                return normalize_scale(float(raw))
            except ValueError:
                pass
        legacy = self._store.get(LEGACY_SIZE_KEY, "normal")
        return normalize_scale(_LEGACY_SIZE_SCALE.get(legacy, SCALE_DEFAULT))

    @property
    def custom_qss_path(self) -> str:
        return self._store.get(QSS_PATH_KEY, "")

    @property
    def has_custom_qss(self) -> bool:
        return bool(self.custom_qss_path)

    # ------------------------------------------------------------ 转换器顺序
    @property
    def converter_order(self) -> list[str]:
        raw = self._store.get_json(CONVERTER_ORDER_KEY, [])
        if not isinstance(raw, list):
            return []
        return [str(item) for item in raw]

    def set_converter_order(self, ids: list[str]) -> None:
        self._store.set(CONVERTER_ORDER_KEY, [str(i) for i in ids])

    def custom_qss_text(self) -> str:
        """读取自定义 QSS 内容；文件不存在或不可读时返回空字符串。"""
        path = self.custom_qss_path
        if not path:
            return ""
        try:
            return _read_stylesheet(Path(path))
        except (OSError, ValueError, UnicodeError):
            return ""

    # ------------------------------------------------------------ 导入 / 清除
    def set_custom_qss(self, path: str | None) -> None:
        """导入 / 清除自定义 QSS。path 为 None 表示清除。"""
        if path is None:
            self.clear_custom_qss()
            return

        resolved = Path(path).expanduser().resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"文件不存在：{resolved}")
        _read_stylesheet(resolved)  # 只做校验；应用时再读一次
        self._store.set(QSS_PATH_KEY, str(resolved))
        self._store.set(_OBSOLETE_MATERIAL_KEY, "")
        self.apply()

    def clear_custom_qss(self) -> None:
        self._store.set(QSS_PATH_KEY, "")
        self._store.set(_OBSOLETE_MATERIAL_KEY, "")
        self.apply()

    # ------------------------------------------------------------ 应用
    def apply(self, theme: str | None = None, scale: int | None = None) -> None:
        """不传参数时按已保存的设置应用；传入则先保存再应用。"""
        if theme is not None:
            theme = normalize_theme(theme)
            self._store.set(THEME_KEY, theme)
        if scale is not None:
            scale = normalize_scale(scale)
            self._store.set(SCALE_KEY, str(scale))

        apply_appearance(self._app, self.theme, self.scale, self.custom_qss_text())
