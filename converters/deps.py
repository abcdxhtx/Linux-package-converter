"""Debian 依赖字段到 Arch 依赖字段的映射（尽力而为）。"""

from __future__ import annotations

import json
import re
from pathlib import Path

# 内置映射表：一个独立的 JSON 文件，直接编辑即可增删条目
BUILTIN_MAP_PATH = Path(__file__).resolve().parent / "data" / "deb_arch_deps.json"

# 用户自定义映射表：放在用户配置目录，不需要改程序文件，
# 且优先级高于内置表（同名条目以用户表为准）。
USER_MAP_FILENAME = "deb_arch_deps.user.json"


def user_map_path() -> Path:
    """用户自定义映射表的位置（跨平台，跟随 QStandardPaths）。"""
    from PySide6.QtCore import QStandardPaths

    base = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppConfigLocation
    )
    # AppConfigLocation 在部分平台上就是 ~/.config，这里再套一层应用目录
    root = (Path(base) if base else Path.home() / ".config") / "softpkg-converter"
    return root / USER_MAP_FILENAME


def _read_map_file(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key).strip().lower(): str(value).strip() for key, value in data.items()}


def load_dependency_map() -> dict[str, str]:
    """内置表 + 用户表合并（用户表优先）。"""
    merged = _read_map_file(BUILTIN_MAP_PATH)
    merged.update(_read_map_file(user_map_path()))
    return merged


def add_user_mapping(source: str, target: str) -> None:
    """把一条映射写进用户表（不动内置表）。"""
    path = user_map_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = _read_map_file(path)
    existing[source.strip().lower()] = target.strip()
    path.write_text(
        json.dumps(existing, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def mapping_stats() -> dict[str, object]:
    """给界面用：两张表各有多少条、用户表在哪。"""
    builtin = _read_map_file(BUILTIN_MAP_PATH)
    user = _read_map_file(user_map_path())
    return {
        "builtin_path": str(BUILTIN_MAP_PATH),
        "builtin_count": len(builtin),
        "user_path": str(user_map_path()),
        "user_count": len(user),
        "total": len({**builtin, **user}),
    }


def _clean_name(name: str) -> str:
    name = name.strip().lower()
    if name.endswith(":any"):
        name = name[:-4]
    # Debian 包名允许小写字母、数字、+、-、.；Arch 包名还允许 @ 和 _
    return re.sub(r"[^a-z0-9@._+-]", "-", name)


def first_dependency_name(token: str) -> str | None:
    token = token.split("|", 1)[0].strip()
    token = re.sub(r"<[^>]*>", "", token)  # build profile
    token = re.sub(r"\[[^\]]*\]", "", token)  # architecture restriction
    if not token or token.startswith("$"):
        return None
    match = re.match(r"[A-Za-z0-9][A-Za-z0-9+._:-]*", token)
    if not match:
        return None
    return _clean_name(match.group(0))


def _split_list(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _version_expression(token: str) -> tuple[str, str] | None:
    """返回 (Arch 比较运算符, 版本)；Debian 的 << / >> 映射为 < / >。"""
    match = re.search(r"\(([^)]*)\)", token)
    if not match:
        return None
    expression = re.sub(r"\s+", "", match.group(1))
    for debian_op, arch_op in (("<<", "<"), (">>", ">"), ("<=", "<="), (">=", ">="), ("=", "=")):
        if expression.startswith(debian_op):
            return arch_op, expression[len(debian_op):].strip()
    return "=", expression.lstrip("=").strip()


# 未映射依赖的处理策略
#   keep    —— 原样写成 Arch 依赖（可能装不上，但信息完整；默认）
#   skip    —— 丢弃，只记日志
#   comment —— 同 skip，并在日志里标为「已跳过」
UNMAPPED_KEEP = "keep"
UNMAPPED_SKIP = "skip"


def parse_dependency_field(
    value: str,
    mapping: dict[str, str],
    warnings: list[str],
    unmapped: str = UNMAPPED_KEEP,
) -> list[str]:
    """解析 Depends / Pre-Depends，返回 Arch depend 列表。

    unmapped 决定未命中映射表的依赖怎么处理：
    - keep（默认）：按 Debian 原名输出，保留信息但可能装不上；
    - skip：不写进包，避免 pacman 报「无法解决依赖」。
    """
    result: list[str] = []
    for token in _split_list(value):
        name = first_dependency_name(token)
        if not name:
            continue
        is_mapped = name in mapping
        if not is_mapped and unmapped != UNMAPPED_KEEP:
            warnings.append(f"依赖未映射，已跳过：{name}")
            continue
        mapped = mapping.get(name, name)
        if not is_mapped:
            warnings.append(f"依赖未映射：{name}（按原名输出，可能无法解析）")
        if mapped not in result:
            result.append(mapped)
        if "(" in token:
            warnings.append(f"已忽略 Debian 版本约束：{token}")
    return result


def parse_optional_field(
    value: str,
    mapping: dict[str, str],
    warnings: list[str],
    unmapped: str = UNMAPPED_KEEP,
) -> list[str]:
    result: list[str] = []
    for token in _split_list(value):
        name = first_dependency_name(token)
        if not name:
            continue
        is_mapped = name in mapping
        if not is_mapped and unmapped != UNMAPPED_KEEP:
            continue
        mapped = mapping.get(name, name)
        if not is_mapped:
            warnings.append(f"推荐依赖未映射：{name}（按原名输出）")
        if mapped not in result:
            result.append(mapped)
    return result


def parse_provides_field(value: str, mapping: dict[str, str], warnings: list[str]) -> list[str]:
    result: list[str] = []
    for token in _split_list(value):
        token = token.strip()
        if not token or token.startswith("$"):
            continue
        name = first_dependency_name(token)
        if not name:
            continue
        mapped = mapping.get(name, name)
        expression = _version_expression(token)
        item = mapped + (f"={expression[1]}" if expression else "")
        if item not in result:
            result.append(item)
    return result


def parse_conflict_field(value: str, mapping: dict[str, str], warnings: list[str]) -> list[str]:
    result: list[str] = []
    for token in _split_list(value):
        name = first_dependency_name(token)
        if not name:
            continue
        mapped = mapping.get(name, name)
        if name not in mapping:
            warnings.append(f"冲突/替换依赖未映射：{name}（暂按同名输出）")
        item = mapped
        expression = _version_expression(token)
        if expression:
            item += expression[0] + expression[1]
        if item not in result:
            result.append(item)
    return result
