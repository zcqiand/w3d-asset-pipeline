#!/usr/bin/env python3
"""suite 门禁 L4 入口：顺序跑两个组件自测，任一非零退出即红。

自测为退出码制式（quality-gate 34 项 / build-pipeline 33 项），非 pytest；
本 runner 只做编排与退出码归一（0=全绿 / 1=任一不过），不改判定语义。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
SELFTESTS = [
    REPO / "quality-gate" / "selftest.py",
    REPO / "build-pipeline" / "test" / "selftest.py",
]


def main() -> int:
    failed = False
    for st in SELFTESTS:
        proc = subprocess.run([sys.executable, "-X", "utf8", str(st)])
        if proc.returncode != 0:
            print(f"[FAIL] {st.relative_to(REPO)} (exit {proc.returncode})")
            failed = True
    if failed:
        print("selftest 有不过项，L4 红。")
        return 1
    print("selftest 全过（双组件）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
