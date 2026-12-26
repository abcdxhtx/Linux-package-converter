#!/usr/bin/env bash
# 一键启动：缺少虚拟环境时自动创建并安装依赖。
set -euo pipefail
cd "$(dirname "$0")"

# 默认使用清华 PyPI 镜像；可通过环境变量 PIP_INDEX_URL 换成其它源。
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"

if [ ! -x .venv/bin/python ]; then
    echo "首次运行：创建虚拟环境并安装依赖…"
    python3 -m venv .venv
    .venv/bin/python -m pip install --upgrade pip -i "$PIP_INDEX_URL" || \
        .venv/bin/python -m pip install --upgrade pip
    .venv/bin/pip install -r requirements.txt -i "$PIP_INDEX_URL" || \
        .venv/bin/pip install -r requirements.txt
fi

# ---- 中文输入（fcitx5）----
# PySide6 自带 Qt，需要能找到系统中的 fcitx5 Qt 插件；同时设置输入法环境变量。
if command -v fcitx5 >/dev/null 2>&1; then
    export QT_IM_MODULE="${QT_IM_MODULE:-fcitx}"
    export GTK_IM_MODULE="${GTK_IM_MODULE:-fcitx}"
    export XMODIFIERS="${XMODIFIERS:-@im=fcitx}"

    PYDIR="$(ls -d .venv/lib/python*/site-packages/PySide6/Qt/plugins/platforminputcontexts 2>/dev/null | head -n1 || true)"
    if [ -n "${PYDIR:-}" ] && [ ! -e "$PYDIR/libfcitx5platforminputcontextplugin.so" ]; then
        for candidate in \
            /usr/lib/qt6/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so \
            /usr/lib/qt/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so; do
            if [ -f "$candidate" ]; then
                ln -sf "$candidate" "$PYDIR/libfcitx5platforminputcontextplugin.so" 2>/dev/null || true
                break
            fi
        done
    fi

    # 若输入法守护进程还没起来，尝试后台启动一次
    if ! pgrep -x fcitx5 >/dev/null 2>&1; then
        fcitx5 -d >/dev/null 2>&1 || true
    fi
fi

exec .venv/bin/python main.py "$@"
