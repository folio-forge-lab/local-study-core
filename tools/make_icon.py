# -*- coding: utf-8 -*-
"""生成 Note Studio 的 .ico 图标（纯 Python，无第三方依赖）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.studio.icon import ensure_icon  # noqa: E402


def main() -> int:
    target = ROOT / "assets" / "note_studio.ico"
    ensure_icon(target)
    print(f"已生成图标：{target}（{target.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
