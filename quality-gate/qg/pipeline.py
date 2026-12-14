"""流水线骨架：资产列表 → 规则引擎 → AI 引擎 → 统一报告。

AI 引擎 run_ai_checks(doc, bin_chunk, glb_dir, cfg) 由 qg/ai_assist.py
提供实现（启发式几何分析的第二检测引擎，输出 verdict 恒 SUSPECT，
不参与判级）；cfg 的 ai_engine.enabled 缺省 false 时跳过。
"""

import argparse
import sys
from pathlib import Path

from . import ai_assist, rules
from . import report as report_mod


def _import_asset_check():
    # 延迟导入：asset-check 目录进 sys.path 依赖 ai_assist/rules 导入时的副作用，
    # 顶部静态导入会被导入排序工具重排到相对导入之前=ModuleNotFoundError。
    import asset_check

    return asset_check


asset_check = _import_asset_check()


def run_ai_checks(doc, bin_chunk, glb_dir, cfg):
    """AI 引擎：enabled=false（缺省）跳过返回空表。

    开启后交由 qg/ai_assist.py 四检测器（破面/非流形/面数超标/贴图缺失）
    执行；全部输出 SUSPECT，只提示人工复核，不影响文件级判定与退出码。
    """
    ai_cfg = cfg.get("engine", {}).get("ai_engine", {})
    if not ai_cfg.get("enabled", False):
        return []
    return ai_assist.run(doc, bin_chunk, glb_dir)


def collect_glb(paths):
    """资产列表收集：文件直接收，目录扫描全部 glb。"""
    files = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files += sorted(p.rglob("*.glb"))
        else:
            files.append(p)
    return files


def run_pipeline(paths, config_path=None, out_base=None):
    """全链执行：解析→规则引擎→AI 挂点→报告双件。

    返回（报告 dict, json 路径, markdown 路径, 退出码）。
    """
    cfg = rules.load_config(config_path)
    files = collect_glb(paths)
    if not files:
        raise FileNotFoundError("没有找到待核验的 glb 文件")

    entries = []
    for path in files:
        try:
            doc, bin_chunk = asset_check.parse_glb(path)
        except (ValueError, KeyError, IndexError, OSError) as exc:
            entries.append(
                {
                    "file": str(path).replace("\\", "/"),
                    "verdict": "FAIL",
                    "items": [
                        {
                            "id": "container",
                            "item": "容器解析",
                            "verdict": "FAIL",
                            "detail": f"无法解析 GLB 容器：{exc}",
                            "suggest": "检查文件完整性后复检",
                        }
                    ],
                }
            )
            continue
        file_verdict, items = rules.run_rule_checks(doc, bin_chunk, path.stem, path.parent, cfg)
        ai_findings = run_ai_checks(doc, bin_chunk, path.parent, cfg)
        for finding in ai_findings:
            items.append(finding)
        entries.append(
            {
                "file": str(path).replace("\\", "/"),
                "verdict": file_verdict,
                "items": items,
            }
        )

    rep = report_mod.build_report(entries)
    json_path = md_path = None
    if out_base:
        json_path, md_path = report_mod.write_report(rep, out_base)
    return rep, json_path, md_path, rep["summary"]["exit_code"]


def main():
    parser = argparse.ArgumentParser(
        prog="quality-gate",
        description="资产质检流水线：按配置核验质检红线，产出统一报告"
        "（json+markdown 双件）。CI 接入形态：看退出码即可判级。",
        epilog="退出码约定：0=全部通过；1=仅警告级；2=任一阻断级。",
    )
    parser.add_argument("paths", nargs="+", help="待核验的 .glb 文件或目录（目录则扫描全部 glb）")
    parser.add_argument(
        "--config", metavar="JSON路径", default=None, help="检查项配置（缺省取 config/checks.json）"
    )
    parser.add_argument(
        "--out", metavar="报告基名", default=None, help="报告输出基名（产出 .json 与 .md 两件）"
    )
    args = parser.parse_args()
    _, json_path, md_path, exit_code = run_pipeline(args.paths, args.config, args.out)
    if json_path:
        print(f"报告已写入 {json_path} 与 {md_path}")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
