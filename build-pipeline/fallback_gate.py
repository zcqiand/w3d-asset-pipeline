# -*- coding: utf-8 -*-
"""回退开关双轨校验接线（IOU-4 第三处：回退开关进流水线）。

词面同形凭据回指 ch22 模板 `lab/ch22/webgpu-dual/web/src/`
（fallback-switch.ts / gpu-detect.ts / dual-track.ts）：第 1 章声明、
第 22 章落地，本章把它接进流水线——构建产物双轨校验挂的还是那一个开关。

口径同源三件沿 ch22（零重写，只核词面）：
  能力检测   requestAdapter（存在性判断在前，null / 异常两条失败路径分别归档）；
  双轨切换   增强轨 webgpu / 基线轨 webgl2 成对出现，任一分支不可省略；
  降级日志   「自动降级到」仅作动作/日志词面。

模板接入名（既有模板名原样引用，零改名）：attachFallbackSwitch /
enableWebGPUFallback。核验对象为构建产物（dist 目录或单文件）中的
.js/.ts 文本：上述词面齐备即判过，任一缺失即判不过（阻断级）。
"""
import sys
from pathlib import Path

# 词面同形凭据（与 ch22 模板逐字同源；本清单即核验依据）
DUAL_TRACK_MARKERS = [
    ("回退开关", "开关本词词面（ch1 声明/ch22 落地同形）"),
    ("增强轨", "双轨切换词面（ch22 dual-track.ts）"),
    ("基线轨", "双轨切换词面（ch22 dual-track.ts）"),
    ("requestAdapter", "能力检测词面（ch22 gpu-detect.ts）"),
    ("webgpu", "增强轨载体词（ch22 TrackName）"),
    ("webgl2", "基线轨载体词（ch22 TrackName）"),
]
# 模板接入名（fallback-switch.ts 既有函数名，任一在产物中即可）
ENTRY_NAMES = ["attachFallbackSwitch", "enableWebGPUFallback"]


def _scan_sources(target):
    """收集待核验文本：目录则收 .js/.ts，文件直收。"""
    target = Path(target)
    if target.is_dir():
        files = sorted(
            p for p in target.rglob("*")
            if p.suffix in (".js", ".ts") and p.is_file()
            and "node_modules" not in p.parts)
    else:
        files = [target]
    return files


def verify_dual_track(target):
    """双轨校验：构建产物挂同一回退开关的词面核验。

    返回 {checked, passed, findings, scanned}；passed=False 为阻断级。
    """
    files = _scan_sources(target)
    if not files:
        return {"checked": True, "passed": False, "scanned": [],
                "findings": ["未找到可核验的 .js/.ts 文本，双轨校验不过"]}
    text = "\n".join(f.read_text(encoding="utf-8", errors="replace")
                     for f in files)
    findings = []
    for marker, note in DUAL_TRACK_MARKERS:
        if marker not in text:
            findings.append(f"词面缺失「{marker}」（{note}）")
    if not any(name in text for name in ENTRY_NAMES):
        findings.append("模板接入名缺失"
                        f"（{'/'.join(ENTRY_NAMES)}，回指 ch22 fallback-switch.ts）")
    return {
        "checked": True,
        "passed": not findings,
        "findings": findings,
        "scanned": [str(f).replace("\\", "/") for f in files],
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("用法：python fallback_gate.py <构建产物目录或文件>")
        sys.exit(2)
    result = verify_dual_track(sys.argv[1])
    for line in result["findings"]:
        print(line or "双轨校验：词面齐备，过")
    print(f"核验文件 {len(result['scanned'])} 个，"
          f"{'过' if result['passed'] else '不过'}")
    sys.exit(0 if result["passed"] else 2)
