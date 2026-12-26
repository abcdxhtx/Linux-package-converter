"""命令行入口：``python -m converters.impl.deb2arch``。"""

from __future__ import annotations

from .converter import main

if __name__ == "__main__":
    raise SystemExit(main())
