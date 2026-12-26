"""应用运行期路径：统一设置文件与转换器目录。

插件自己的数据不在这里定义——它写在各自转换器目录下的 ``data/`` 里
（见 ``converters.settings_store``）。
"""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 应用自身的设置（主题、缩放、自定义 QSS 等）统一存到这一个文件
CONFIG_DIR = PROJECT_ROOT / "config"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

# 转换器（插件）所在目录
CONVERTERS_DIR = PROJECT_ROOT / "converters"
CONVERTERS_IMPL_DIR = CONVERTERS_DIR / "impl"
