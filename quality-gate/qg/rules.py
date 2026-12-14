"""规则引擎：加载检查项配置，逐项执行核验，产出 PASS/WARN/FAIL 判定。

判定制式沿用 asset_check 的 VERDICT_RANK / worst；阈值不落本文件，
按配置里的 *_ref 引用键从 asset_check.THRESHOLDS 取值
（source: ch11 红线体系）。
"""

import json
import sys
from pathlib import Path

# 权威件引入：阈值与四类检查函数只从这里来
_ASSET_CHECK_DIR = Path(__file__).resolve().parents[2] / "asset-check"
sys.path.insert(0, str(_ASSET_CHECK_DIR))
import asset_check  # noqa: E402

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "checks.json"

# 规则引擎通用建议：按检查项 id × 判定级给出处理指向。
# 规则引擎建议维持 GENERIC_SUGGEST；AI 谱面的精修工序映射表在
# qg/ai_assist.py（AI_REFINEMENT_MAPPING，谱面四项 → ch16 真实工序）
REFINEMENT_MAPPING = {}

GENERIC_SUGGEST = {
    "triangles": {
        "FAIL": "面数超阻断线：简化网格或拆分资产，回落后复检",
        "WARN": "面数落警告区间：压缩面数至警告线以内后复检",
    },
    "naming": {
        "FAIL": "名称不合小写连字符风格：统一改名后复检",
    },
    "textures": {
        "FAIL": "贴图单边超上限：降档重导出后复检",
        "WARN": "边长不是 2 的幂：按 2 的幂档位重导出后复检",
    },
    "materials": {
        "FAIL": "网格图元材质完整性不达标：补挂材质或补基础色通道后复检",
    },
}


def suggest_for(check_id, verdict):
    """取通用建议；映射表未登记的项返回空串（占位待后续版本填充）。"""
    generic = GENERIC_SUGGEST.get(check_id, {}).get(verdict, "")
    mapped = REFINEMENT_MAPPING.get((check_id, verdict), "")
    return mapped or generic


def load_config(config_path=None):
    """读取检查项配置；缺省取 config/checks.json。"""
    path = Path(config_path) if config_path else DEFAULT_CONFIG
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if cfg.get("threshold_source", "") == "":
        raise ValueError("配置缺少 threshold_source 声明")
    return cfg


def resolve_thresholds(params):
    """把配置里的 *_ref 引用键换成 asset_check.THRESHOLDS 的实际取值。

    本函数是唯一取数口：配置与规则文件里都不出现数值字面量。
    """
    limit = {}
    for key, value in params.items():
        if key.endswith("_ref"):
            if value not in asset_check.THRESHOLDS:
                raise KeyError(f"阈值引用键未登记：{value}")
            # 结果键用 THRESHOLDS 规范键名，与 asset_check 检查函数对齐
            limit[value] = asset_check.THRESHOLDS[value]
    return limit


def _check_triangles(doc, glb_dir, stem, limit):  # noqa: ARG001 — 统一调度签名（CHECK_HANDLERS 同形），未用形参按接口保留
    return asset_check.check_triangles(doc, limit)


def _check_naming(doc, glb_dir, stem, limit):  # noqa: ARG001 — 统一调度签名（CHECK_HANDLERS 同形），未用形参按接口保留
    return asset_check.check_naming(doc, stem)


def _check_textures(doc, glb_dir, stem, limit):  # noqa: ARG001 — 统一调度签名（CHECK_HANDLERS 同形），stem 未用按接口保留
    return asset_check.check_textures(doc, _CTX["bin_chunk"], glb_dir, limit)


def _check_materials(doc, glb_dir, stem, limit):  # noqa: ARG001 — 统一调度签名（CHECK_HANDLERS 同形），未用形参按接口保留
    return asset_check.check_materials(doc)


# 检查项 id → 执行函数（判定制式与 asset_check 同源）
CHECK_HANDLERS = {
    "triangles": _check_triangles,
    "naming": _check_naming,
    "textures": _check_textures,
    "materials": _check_materials,
}

# check_textures 需要二进制段，解析产物经此上下文传入（流水线单文件串行执行）
_CTX = {"bin_chunk": b""}


def run_rule_checks(doc, bin_chunk, stem, glb_dir, cfg):
    """按配置逐项核验单个资产文档。

    返回逐项结果列表，每项含 id/item/verdict/detail/suggest 字段；
    文件级判定按 VERDICT_RANK 取最劣。
    """
    _CTX["bin_chunk"] = bin_chunk
    items = []
    verdicts = []
    for check in cfg["checks"]:
        check_id = check["id"]
        handler = CHECK_HANDLERS.get(check_id)
        if handler is None:
            raise KeyError(f"检查项无执行函数：{check_id}")
        limit = resolve_thresholds(check.get("params", {}))
        verdict, detail = handler(doc, glb_dir, stem, limit)
        items.append(
            {
                "id": check_id,
                "item": check["category"],
                "verdict": verdict,
                "detail": detail,
                "suggest": suggest_for(check_id, verdict),
            }
        )
        verdicts.append(verdict)
    file_verdict = asset_check.worst([(v, None) for v in verdicts])
    return file_verdict, items
