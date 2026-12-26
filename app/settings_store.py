"""应用设置的持久化：所有偏好统一存到一个 JSON 文件里。

文件位置见 ``app.paths.SETTINGS_FILE``（默认 ``<项目>/config/settings.json``）。
键名沿用扁平写法（如 ``appearance/theme``），与旧版 QSettings 迁移解耦。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.paths import SETTINGS_FILE


class SettingsStore:
    """单文件 JSON 设置存储。"""

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path is not None else SETTINGS_FILE
        self._data: dict[str, object] = self._load()
        if not self._path.exists():
            self._save()

    @property
    def path(self) -> Path:
        return self._path

    # ------------------------------------------------------------------ 读写
    def _load(self) -> dict[str, object]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        tmp.replace(self._path)

    def get(self, key: str, default: str = "") -> str:
        value = self._data.get(key, default)
        return default if value is None else str(value)

    def get_json(self, key: str, default: object = None) -> object:
        """读取原始 JSON 值（列表 / 字典等），不存在时返回 default。"""
        value = self._data.get(key, default)
        return default if value is None else value

    def set(self, key: str, value: object) -> None:
        self._data[key] = value
        self._save()

    def ensure_exists(self) -> Path:
        """确保设置文件存在（供「打开设置文件」按钮使用）。"""
        if not self._path.exists():
            self._save()
        return self._path
