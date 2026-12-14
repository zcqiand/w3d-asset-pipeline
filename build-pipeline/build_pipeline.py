"""build-pipeline：资产构建流水线编排主链（第 29 章交付物）。

四段流水线：
  ① 提交收集    资产路径 + 版本号入队，路径不存在即门前拦截；
  ② 质检段      调 asset-check（三档退出码）与 quality-gate（判级退出码），
                只传路径与检查项配置，两个组件零改写——第 27 章留了话：
                接入持续集成时检查组件不再另写，本段兑现这句话；
  ③ 压缩段      compress-pipeline 参数化接入，走它既有的 --input/--scheme
                参数面，选型依据回指第 9 章压缩取舍矩阵（原理只讲过那一次）；
  ④ 校验集成段  版本回归核对 + 回退开关双轨校验接线（IOU-4 第三处，
                词面同形回指 ch22 模板）+ 产物清单落盘。

统一退出码表达：沿用 asset-check 既有三档约定（ch11 接口位，零另立口径）：
  0 = 四段全过；
  1 = 仅警告级（质检段出现警告级，可入库须整改）；
  2 = 任一阻断级（质检不过 / 压缩失败 / 双轨校验不过）。
阻断即停语义只覆盖提交收集与质检两段：任一阻断，门禁停住后续段；
压缩与校验集成段的失败与退出码判级的关系不变（仍判 2），不停后续段。

持续集成接入形态：一条命令、一个退出码——
  python -X utf8 build_pipeline.py <资产.glb 或目录> --version v1
零平台绑定：不依赖任何持续集成平台配置文件，看退出码即可判级。
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPO = BASE.parent
ASSET_CHECK_CLI = REPO / "asset-check" / "asset_check.py"
QUALITY_GATE_DIR = REPO / "quality-gate"
QUALITY_GATE_CONFIG = QUALITY_GATE_DIR / "config" / "checks.json"
COMPRESS_DIR = REPO / "compress-pipeline"

sys.path.insert(0, str(BASE))
from fallback_gate import verify_dual_track  # noqa: E402
from version_registry import (  # noqa: E402
    fingerprint,
    load_registry,
    register_version,
    verify_against,
)


# ---------------------------------------------------------------------------
# ① 提交收集
# ---------------------------------------------------------------------------
def stage_submit(paths, version):
    """资产路径 + 版本号入队：文件直接收，目录扫描全部 glb。

    返回队列元素 {path, version}；任一路径不存在即门前拦截（阻断级）。
    """
    queue, missing = [], []
    seen = set()
    for raw in paths:
        p = Path(raw)
        candidates = sorted(p.rglob("*.glb")) if p.is_dir() else [p]
        for c in candidates:
            if not c.exists():
                missing.append(str(c))
                continue
            key = str(c.resolve())
            if key in seen:
                continue
            seen.add(key)
            queue.append({"path": key, "version": version})
    receipt = {
        "stage": "submit",
        "queued": len(queue),
        "assets": [q["path"] for q in queue],
        "version": version,
        "missing": missing,
        "blocking": bool(missing),
    }
    return queue, receipt


# ---------------------------------------------------------------------------
# ② 质检段：两个被复用组件各走一条命令、各回一个退出码
# ---------------------------------------------------------------------------
def run_asset_check(paths, report_path):
    """asset-check 命令行入口：一条命令、一个退出码（ch11 预留接口位）。

    组件零改写，本函数只拼命令行参数并接住退出码。
    """
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        str(ASSET_CHECK_CLI),
        *[str(p) for p in paths],
        "--report",
        str(report_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode, proc.stdout, proc.stderr


def run_quality_gate(paths, out_base):
    """quality-gate 命令行入口：只传检查项配置与报告基名，引擎零改写。

    在 quality-gate 目录下以模块方式运行（沿其 README 用法），
    退出码即判级退出码（0/1/2，口径与 asset-check 同源）。
    """
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "qg.pipeline",
        *[str(p) for p in paths],
        "--config",
        str(QUALITY_GATE_CONFIG),
        "--out",
        str(out_base),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(QUALITY_GATE_DIR),
    )
    return proc.returncode, proc.stdout, proc.stderr


def stage_quality(queue, out_dir):
    """质检段：asset-check 三档退出码 + quality-gate 判级退出码。

    任一组件回 2 即门禁阻断：流水线在此停住，压缩段不再执行。
    """
    assets = [q["path"] for q in queue]
    ac_code, ac_out, ac_err = run_asset_check(assets, out_dir / "asset-check-report.json")
    qg_code, qg_out, qg_err = run_quality_gate(assets, out_dir / "quality-gate-report")
    code = max(ac_code, qg_code)
    receipt = {
        "stage": "quality",
        "asset_check_exit": ac_code,
        "quality_gate_exit": qg_code,
        "stage_exit": code,
        "blocking": code == 2,
        "asset_check_tail": (ac_out + ac_err).strip().splitlines()[-1:]
        if (ac_out + ac_err).strip()
        else [],
        "quality_gate_tail": (qg_out + qg_err).strip().splitlines()[-1:]
        if (qg_out + qg_err).strip()
        else [],
    }
    return code, receipt


# ---------------------------------------------------------------------------
# ③ 压缩段：compress-pipeline 参数化接入
# ---------------------------------------------------------------------------
def stage_compress(queue, schemes):
    """压缩段：逐件调 compress-pipeline，输入输出全走它的既有参数面。

    --scheme 取值沿组件原口径（baseline|draco|ktx2|meshopt|combo|逗号组合），
    选型依据回指第 9 章压缩取舍矩阵，本段零新写压缩逻辑。
    产物落在输入资产旁（组件既有行为：<去扩展名>-<方案>.glb）。
    """
    node = shutil.which("node")
    artifacts, failures = [], []
    if node is None:
        failures.append("未找到 node 运行时，压缩段无法执行")
    else:
        for q in queue:
            src = Path(q["path"])
            # 相对路径接入：compress-pipeline 的 IO 层会把 Windows 盘符误读成
            # URI 协议（组件内既有注记），故 cwd 取资产所在目录、只传文件名，
            # 脚本本体用绝对路径（模块解析随脚本位置，不受 cwd 影响）
            cmd = [
                node,
                str(COMPRESS_DIR / "compress.mjs"),
                "--input",
                src.name,
                "--scheme",
                schemes,
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(src.parent),
            )
            if proc.returncode != 0:
                failures.append(
                    f"{src.name} 压缩失败（退出码 {proc.returncode}）："
                    f"{(proc.stderr or proc.stdout).strip().splitlines()[-1:]}"
                )
                continue
            for scheme in schemes.split(","):
                stem = str(src).replace("\\", "/")
                stem = stem[: stem.rfind(".")]
                out_path = Path(f"{stem}-{scheme}.glb")
                if out_path.exists():
                    artifacts.append(
                        {
                            "source": str(src).replace("\\", "/"),
                            "scheme": scheme,
                            "artifact": str(out_path).replace("\\", "/"),
                            "bytes": out_path.stat().st_size,
                        }
                    )
    receipt = {
        "stage": "compress",
        "schemes": schemes,
        "artifacts": artifacts,
        "failures": failures,
        "stage_exit": 2 if failures else 0,
        "blocking": bool(failures),
    }
    return receipt


# ---------------------------------------------------------------------------
# ④ 校验集成段：版本回归核对 + 回退开关双轨校验 + 产物清单
# ---------------------------------------------------------------------------
def stage_verify(queue, artifacts, out_dir, registry_path, dist_dir):
    """校验集成段三件事：

    1. 版本回归核对：资产变更前后指纹对照 + 版本号登记
       （判定口径回指第 11 章表 11-1——只有过了质检段的资产才进登记，
        本模块零复述判据数值，见 version_registry.py 注释）；
    2. 回退开关双轨校验：构建产物挂同一开关的词面核验
       （IOU-4 第三处，词面同形回指 ch22 模板，见 fallback_gate.py）；
    3. 产物清单：四段产物汇总落盘，供上线验收逐项核验。
    """
    fingerprints = {a["artifact"]: fingerprint(Path(a["artifact"])) for a in artifacts}
    fingerprints.update({q["path"]: fingerprint(Path(q["path"])) for q in queue})
    regression = {"changed": [], "added": [], "removed": [], "unchanged": []}
    if registry_path is not None:
        # 登记文件为追加制（{"records": [...]}，每轮一条记录），比对基准取
        # 上一条记录的 assets 指纹；文件尚不存在或登记内尚无记录（首轮）
        # 则如实判首建——基准为空、全部计为新增
        # （判定口径回指表 11-1，零复述数值）
        prev_records = (
            load_registry(registry_path).get("records", []) if registry_path.exists() else []
        )
        prev_fp = prev_records[-1].get("assets", {}) if prev_records else {}
        regression = verify_against(prev_fp, fingerprints)
    register_receipt = None
    if registry_path is not None and not regression["changed"]:
        register_receipt = register_version(
            registry_path,
            queue[0]["version"],
            fingerprints,
            gate={"stage": "verify", "manifest": True},
        )

    dual = (
        verify_dual_track(dist_dir)
        if dist_dir is not None
        else {"checked": False, "passed": True, "findings": ["未提供构建产物目录，双轨校验跳过"]}
    )

    manifest = {
        "stage": "verify",
        "assets": [q["path"] for q in queue],
        "artifacts": artifacts,
        "regression": regression,
        "version_registered": register_receipt is not None,
        "dual_track": dual,
        "stage_exit": 0 if dual.get("passed", True) else 2,
        "blocking": not dual.get("passed", True),
    }
    (out_dir / "artifact-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


# ---------------------------------------------------------------------------
# 编排主链
# ---------------------------------------------------------------------------
def run_pipeline(
    paths, version, schemes="baseline", dist_dir=None, registry_path=None, out_dir=None
):
    """四段顺序编排；提交收集与质检任一阻断即停，回执与统一退出码一并落盘。"""
    out_dir = (
        Path(out_dir) if out_dir else BASE / "output" / "runs" / time.strftime("%Y%m%d-%H%M%S")
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    receipts = []
    queue, sub_receipt = stage_submit(paths, version)
    receipts.append(sub_receipt)
    exit_code = 2 if sub_receipt["blocking"] else 0

    qg_code, q_receipt = 0, {"stage": "quality", "skipped": True}
    c_receipt = {"stage": "compress", "skipped": True}
    v_receipt = {"stage": "verify", "skipped": True}
    artifacts = []
    if not sub_receipt["blocking"]:
        qg_code, q_receipt = stage_quality(queue, out_dir)
        exit_code = max(exit_code, qg_code)
        if qg_code != 2:
            c_receipt = stage_compress(queue, schemes)
            exit_code = max(exit_code, c_receipt["stage_exit"])
            artifacts = c_receipt.get("artifacts", [])
            dist = Path(dist_dir) if dist_dir else None
            registry = Path(registry_path) if registry_path else None
            v_receipt = stage_verify(queue, artifacts, out_dir, registry, dist)
            exit_code = max(exit_code, v_receipt["stage_exit"])
    # 四段回执全形状落盘：被门禁拦下的段以 skipped 标记留痕，供逐段核验
    receipts.append(q_receipt)
    receipts.append(c_receipt)
    receipts.append(v_receipt)

    receipt = {
        "tool": "build-pipeline",
        "version": version,
        "stages": receipts,
        "artifacts": artifacts,
        "exit_code": exit_code,
    }
    (out_dir / "pipeline-receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return receipt


def main():
    parser = argparse.ArgumentParser(
        prog="build-pipeline",
        description="资产构建流水线：提交收集→质检→压缩→校验集成四段编排，"
        "被复用组件零改写只接线。持续集成接入形态：一条命令、一个退出码。",
        epilog="退出码约定（沿 asset-check 三档，ch11 接口位）："
        "0=四段全过；1=仅警告级；2=任一阻断级"
        "（提交收集与质检阻断即停后续段；压缩/校验段失败计告警，不停链）。",
    )
    parser.add_argument("paths", nargs="+", help="待构建的 .glb 文件或目录（目录则扫描全部 glb）")
    parser.add_argument("--version", required=True, help="本轮资产版本号（进版本登记）")
    parser.add_argument(
        "--schemes", default="baseline", help="压缩方案（沿 compress-pipeline 原口径，逗号组合）"
    )
    parser.add_argument(
        "--dist", default=None, help="前端构建产物目录（提供则执行回退开关双轨校验）"
    )
    parser.add_argument(
        "--registry", default=None, help="版本登记文件路径（提供则做版本回归核对与登记）"
    )
    parser.add_argument("--out", default=None, help="本轮回执与报告输出目录")
    args = parser.parse_args()
    receipt = run_pipeline(
        args.paths, args.version, args.schemes, args.dist, args.registry, args.out
    )
    stages = {r["stage"]: r for r in receipt["stages"]}
    print(f"\n流水线收束：退出码 {receipt['exit_code']}")
    print(f"  提交收集：入队 {stages['submit']['queued']} 件")
    if not stages["quality"].get("skipped"):
        print(
            f"  质检段：asset-check 退出码 {stages['quality']['asset_check_exit']}"
            f"，quality-gate 判级退出码 {stages['quality']['quality_gate_exit']}"
        )
    if not stages["compress"].get("skipped"):
        print(f"  压缩段：产物 {len(stages['compress']['artifacts'])} 件")
    if not stages["verify"].get("skipped"):
        print(
            f"  校验集成段：产物清单已落盘（双轨校验"
            f"{'过' if stages['verify']['dual_track'].get('passed') else '不过'}）"
        )
    sys.exit(receipt["exit_code"])


if __name__ == "__main__":
    main()
