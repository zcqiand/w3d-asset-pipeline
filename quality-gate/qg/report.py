"""统一报告结构：文件/项/判定/读数/建议 五字段起步，json + markdown 双件输出。

本模块的报告 schema 是流水线对下游消费方的对接契约，定稿后消费方
不得另立格式；扩展只允许追加字段，不允许改既有字段语义。
"""

import json
from pathlib import Path

SCHEMA = "quality-gate/report@1.0"

VERDICT_LABEL = {
    "PASS": "合格（零阻断零警告）",
    "WARN": "警告级（可入库须整改）",
    "FAIL": "阻断级（不可入库）",
}


def item_entry(check_result):
    """逐项结果转契约字段：读数字段固定名 reading，建议字段固定名 suggest。"""
    return {
        "item": check_result["item"],
        "id": check_result["id"],
        "verdict": check_result["verdict"],
        "reading": check_result["detail"],
        "suggest": check_result["suggest"],
    }


def build_report(entries):
    """装配报告：entries 为逐文件结果列表（file/verdict/items 三键）。

    summary 记录各级件数与退出码，退出码沿用 asset_check 约定
    （0=全部通过；1=仅警告级；2=任一阻断级）。
    """
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    files = []
    for entry in entries:
        counts[entry["verdict"]] += 1
        files.append(
            {
                "file": entry["file"],
                "verdict": entry["verdict"],
                "verdict_label": VERDICT_LABEL[entry["verdict"]],
                "items": [item_entry(it) for it in entry["items"]],
            }
        )
    if counts["FAIL"]:
        exit_code = 2
    elif counts["WARN"]:
        exit_code = 1
    else:
        exit_code = 0
    return {
        "tool": "quality-gate",
        "schema": SCHEMA,
        "files": files,
        "summary": {
            "total": len(entries),
            "pass": counts["PASS"],
            "warn": counts["WARN"],
            "fail": counts["FAIL"],
            "exit_code": exit_code,
        },
    }


def render_markdown(report):
    """同源渲染 markdown：一张总表 + 每件一节逐项明细。"""
    lines = ["# 资产质检报告", ""]
    summary = report["summary"]
    lines.append(
        f"共 {summary['total']} 件：合格 {summary['pass']}，"
        f"警告级 {summary['warn']}，阻断级 {summary['fail']}；"
        f"退出码 {summary['exit_code']}。"
    )
    lines.append("")
    lines.append("| 文件 | 判定 |")
    lines.append("| --- | --- |")
    for f in report["files"]:
        lines.append(f"| {f['file']} | {f['verdict']} |")
    lines.append("")
    for f in report["files"]:
        lines.append(f"## {f['file']}")
        lines.append("")
        lines.append(f"判定：{f['verdict_label']}")
        lines.append("")
        lines.append("| 项 | 判定 | 读数 | 建议 |")
        lines.append("| --- | --- | --- | --- |")
        for it in f["items"]:
            reading = it["reading"].replace("|", "\\|")
            suggest = it["suggest"].replace("|", "\\|") or "—"
            lines.append(f"| {it['item']} | {it['verdict']} | {reading} | {suggest} |")
        lines.append("")
    return "\n".join(lines)


def write_report(report, out_base):
    """按基名写双件：<基名>.json 与 <基名>.md，返回两件路径。"""
    base = Path(out_base)
    json_path = base.with_suffix(".json")
    md_path = base.with_suffix(".md")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path
