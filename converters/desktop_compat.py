"""可选的 Electron 桌面入口兼容处理。

仅在转换器设置中显式开启时调用：给 Electron 应用的 .desktop 启动项追加
``--ozone-platform=wayland`` 和 ``--enable-wayland-ime``，用于解决 Wayland
下无法输入中文的问题。关闭该选项时转换流程不会修改任何文件。
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import Callable

Logger = Callable[[str], None]

WAYLAND_FLAGS = ("--ozone-platform=wayland", "--enable-wayland-ime")


def enable_electron_wayland_ime(
    staging: Path, log: Logger | None = None
) -> list[str]:
    """为 Electron 应用的 .desktop 启动项添加 Wayland 输入法参数。

    返回被修改的 .desktop 文件名列表。
    """
    roots = _electron_roots(staging)
    if not roots:
        return []

    applications = staging / "usr" / "share" / "applications"
    if not applications.is_dir():
        return []

    patched: list[str] = []
    for desktop in sorted(applications.glob("*.desktop")):
        try:
            original = desktop.read_text(encoding="utf-8")
        except OSError:
            continue
        lines = original.splitlines()
        changed = False
        for index, line in enumerate(lines):
            stripped = line.strip()
            if not stripped.startswith("Exec="):
                continue
            value = stripped[len("Exec="):].strip()
            try:
                tokens = shlex.split(value)
            except ValueError:
                continue
            if not tokens or not tokens[0].startswith("/"):
                continue
            executable = tokens[0].lstrip("/")
            if not any(
                executable == root or executable.startswith(root + "/")
                for root in roots
            ):
                continue

            missing = [flag for flag in WAYLAND_FLAGS if flag not in tokens]
            if not missing:
                continue

            insert_at = next(
                (i for i, token in enumerate(tokens) if token.startswith("%")),
                len(tokens),
            )
            tokens[insert_at:insert_at] = missing
            lines[index] = "Exec=" + " ".join(_quote_token(token) for token in tokens)
            changed = True

        if not changed:
            continue
        text = "\n".join(lines)
        if original.endswith("\n"):
            text += "\n"
        desktop.write_text(text, encoding="utf-8")
        patched.append(desktop.name)
        if log is not None:
            log(f"为 Electron 桌面入口添加 Wayland 输入法参数：{desktop.name}")

    return patched


def _quote_token(token: str) -> str:
    if not token or any(char.isspace() for char in token):
        escaped = token.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return token


def _electron_roots(staging: Path) -> list[str]:
    roots: list[str] = []
    for sandbox in staging.rglob("chrome-sandbox"):
        if sandbox.is_symlink() or not sandbox.is_file():
            continue
        root = sandbox.parent
        if not ((root / "resources").exists() or (root / "locales").exists()):
            continue
        roots.append(root.relative_to(staging).as_posix())
    return sorted(set(roots))
