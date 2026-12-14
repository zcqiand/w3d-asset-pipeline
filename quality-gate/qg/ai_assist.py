"""AI 辅助检测引擎：与规则引擎并行的第二检测引擎（启发式几何分析）。

诚实声明：本引擎为启发式几何分析实现的辅助检测，不使用神经网络模型；
「AI 辅助检测」词面指其在流水线中的角色（与规则引擎并行的第二引擎），
机制以本文件实现为准——正文关于本引擎的机制描述以此为准绳。

检测器组（纯启发式，stdlib 实现零新依赖；禁网络/LLM API 调用，CI 无头可跑）：
  破面      退化三角形 census：三角面内重复顶点索引，或三顶点叉积精确为零
            （零面积），从索引面表直接算；
  非流形    边使用计数：同一条边被超过 2 个面共用的边数 census；
  面数超标  三角面数落警告线与阻断线之间的预警带时出「疑似+复核建议」，
            判 FAIL/WARN 仍归规则引擎，本检测器不判级（分立）；
  贴图缺失  doc 引用了 image 但来源悬挂（判「引用悬挂」：二进制段越界、
            data URI 解不开、外链文件缺失或零字节；与规则引擎的完整性与
            尺寸判定分立，规则判完整性，本检测器判引用悬挂）。

判定与报告制式：
  - 全部输出 verdict 恒为 SUSPECT，不产生 FAIL/WARN 判定词，不影响
    文件级判定与退出码；报告 schema 不变（file/item/verdict/reading/suggest）；
  - 输出字段与规则引擎同构（id/item/verdict/detail/suggest），detail 内嵌
    confidence 读数，confidence 数值另存于 finding 的 confidence 键
    （不入报告契约字段）；评分公式写死在各检测器 docstring；
  - 谱面项名逐字沿 ch15 表 15-2：破面/非流形/面数超标/贴图缺失，禁增删改；
  - suggest 接 AI_REFINEMENT_MAPPING：谱面四项 → ch16 精修线真实工序
    （工序名照录 web3d-engineering-book/lab/ch16/ai-refinery/README.md，
    不杜撰）。

阈值零复制：面数预警带取值经 import asset_check 从 THRESHOLDS 读取。
"""

import base64
import struct
import sys
from pathlib import Path

# 权威件引入：面数预警带只从 THRESHOLDS 取值
_ASSET_CHECK_DIR = Path(__file__).resolve().parents[2] / "asset-check"
sys.path.insert(0, str(_ASSET_CHECK_DIR))
import asset_check  # noqa: E402

SUSPECT = "SUSPECT"

# 谱面项名逐字沿 ch15 表 15-2，禁增删改
ITEM_DEGENERATE = "破面"
ITEM_NONMANIFOLD = "非流形"
ITEM_OVERCOUNT = "面数超标"
ITEM_TEX_MISSING = "贴图缺失"

# 精修工序映射表：谱面四项 → ch16 精修线工序建议。工序名照录
# web3d-engineering-book/lab/ch16/ai-refinery/README.md 的流水线节名
# （诊断 → 几何清理 → 体素重拓扑 → 法线/AO 烘焙）与 blender/ 脚本名。
AI_REFINEMENT_MAPPING = {
    ITEM_DEGENERATE: (
        "走 ch16 精修线「几何清理」工序（blender/clean_high.py：剔尖刺、丢碎屑、统一绕向）后复检"
    ),
    ITEM_NONMANIFOLD: (
        "走 ch16 精修线「体素重拓扑」工序（blender/voxel_topo.py：体素重网格根治）后复检"
    ),
    ITEM_OVERCOUNT: ("走 ch16 精修线「体素重拓扑」工序（blender/voxel_topo.py：重网格降面）后复检"),
    ITEM_TEX_MISSING: (
        "先走 ch16 精修线「诊断」工序（blender/diagnose.py）定位引用来源：色贴图重导出补齐，"
        "法线/AO 通道可走「法线/AO 烘焙」工序（blender/bake.py）补齐"
    ),
}

_COMPONENT_NUM = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
_COMPONENT_FMT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
_COMPONENT_SIZE = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}


def _read_accessor(doc, bin_chunk, accessor_idx):
    """按 bufferView 逐元素读 accessor；解析不动（缺段/越界）返回空表。"""
    out = []
    try:
        acc = doc["accessors"][accessor_idx]
        view = doc["bufferViews"][acc["bufferView"]]
        num = _COMPONENT_NUM[acc["type"]]
        fmt = "<" + _COMPONENT_FMT[acc["componentType"]] * num
        size = _COMPONENT_SIZE[acc["componentType"]]
        stride = view.get("byteStride") or num * size
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        for i in range(acc["count"]):
            out.append(struct.unpack_from(fmt, bin_chunk, start + i * stride))
    except (KeyError, IndexError, struct.error, TypeError):
        return []
    return out


def _prim_faces(doc, bin_chunk):
    """逐图元产出（顶点序号面表, 顶点坐标表）。

    有索引图元按索引三元组分组；无索引图元按顶点序三元分组。
    坐标表解不出来时返回空表（面表仍可按序号算拓扑类 census）。
    """
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pos = _read_accessor(doc, bin_chunk, prim.get("attributes", {}).get("POSITION"))
            if "indices" in prim:
                idx = [t[0] for t in _read_accessor(doc, bin_chunk, prim["indices"])]
                faces = [tuple(idx[i : i + 3]) for i in range(0, len(idx) - 2, 3)]
            else:
                faces = [tuple(range(i, i + 3)) for i in range(0, len(pos) - 2, 3)]
            yield faces, pos


def _finding(item, check_id, reading, confidence):
    """装配谱面项：verdict 恒 SUSPECT，suggest 接精修工序映射表。"""
    return {
        "id": check_id,
        "item": item,
        "verdict": SUSPECT,
        "detail": reading,
        "suggest": AI_REFINEMENT_MAPPING[item],
        "confidence": confidence,
    }


def detect_degenerate(doc, bin_chunk):
    """破面：退化三角形 census（面内重复顶点索引，或叉积精确为零的零面积）。

    零面积只计叉积三个分量精确为零的情形，不计近退化窄三角——阈值主观
    成分不进本检测器，读数保持确定性。

    confidence 公式（写死）：ratio = 破面数 / 面总数；
    confidence = round(min(1.0, 0.6 + 0.4 * min(1.0, ratio / 0.05)), 2)
    ——占比 5% 及以上取满分 1.0，占比为零不出项。
    """
    degenerate = 0
    total = 0
    for faces, pos in _prim_faces(doc, bin_chunk):
        for face in faces:
            total += 1
            if len(set(face)) < 3:
                degenerate += 1
            elif pos and max(face) < len(pos):
                (ax, ay, az), (bx, by, bz), (cx, cy, cz) = (
                    pos[face[0]],
                    pos[face[1]],
                    pos[face[2]],
                )
                ux, uy, uz = bx - ax, by - ay, bz - az
                vx, vy, vz = cx - ax, cy - ay, cz - az
                if (
                    uy * vz - uz * vy == 0.0
                    and uz * vx - ux * vz == 0.0
                    and ux * vy - uy * vx == 0.0
                ):
                    degenerate += 1
    if not total or not degenerate:
        return None
    ratio = degenerate / total
    confidence = round(min(1.0, 0.6 + 0.4 * min(1.0, ratio / 0.05)), 2)
    return _finding(
        ITEM_DEGENERATE,
        "ai-degenerate",
        f"实测 {degenerate}/{total} 面退化（零面积或面内重复顶点索引，confidence {confidence}）",
        confidence,
    )


def detect_nonmanifold(doc, bin_chunk):
    """非流形：一条边被 >2 个面共用的边数 census（无向边）。

    confidence 公式（写死）：ratio = 超用边数 / 出现过的不同边数；
    confidence = round(min(1.0, 0.6 + 0.4 * min(1.0, ratio / 0.02)), 2)
    ——超用边占比 2% 及以上取满分 1.0，无超用边不出项。
    """
    edge_use = {}
    for faces, _pos in _prim_faces(doc, bin_chunk):
        for face in faces:
            for k in range(3):
                a, b = face[k], face[(k + 1) % 3]
                edge = (a, b) if a <= b else (b, a)
                edge_use[edge] = edge_use.get(edge, 0) + 1
    over = [e for e, n in edge_use.items() if n > 2]
    if not edge_use or not over:
        return None
    ratio = len(over) / len(edge_use)
    confidence = round(min(1.0, 0.6 + 0.4 * min(1.0, ratio / 0.02)), 2)
    return _finding(
        ITEM_NONMANIFOLD,
        "ai-nonmanifold",
        f"实测 {len(over)} 条边被 3 个以上面共用（共 {len(edge_use)} 条不同边，"
        f"confidence {confidence}）",
        confidence,
    )


def _declared_facecount(doc):
    """三角面数按存取器声明计数（与 asset_check.check_triangles 同口径）。"""
    total = 0
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "indices" in prim:
                count = doc["accessors"][prim["indices"]]["count"]
            else:
                count = doc["accessors"][prim["attributes"]["POSITION"]]["count"]
            total += count // 3
    return total


def detect_overcount(doc):
    """面数超标风险：面数落（警告线, 阻断线] 预警带时出疑似项。

    数值经 asset_check.THRESHOLDS 取值（零复制）；判级仍归规则引擎，
    本检测器只出「疑似+复核建议」，不判 FAIL。

    confidence 公式（写死）：带内线性插值，
    confidence = round(0.3 + 0.7 * (面数-警告线) / (阻断线-警告线), 2)
    ——贴警告线 0.3，贴阻断线 1.0；带外不出项。
    """
    total = _declared_facecount(doc)
    warn = asset_check.THRESHOLDS["triangles_warn"]
    block = asset_check.THRESHOLDS["triangles_block"]
    if not warn < total <= block:
        return None
    confidence = round(0.3 + 0.7 * (total - warn) / (block - warn), 2)
    return _finding(
        ITEM_OVERCOUNT,
        "ai-facecount",
        f"三角面数实测 {total}，落警告线 {warn} 与阻断线 {block} 之间的"
        f"预警带（confidence {confidence}），建议复核",
        confidence,
    )


def _view_bytes(doc, bin_chunk, view_idx):
    """取 bufferView 指向的二进制段切片；越界/缺段返回空字节串。"""
    try:
        view = doc["bufferViews"][view_idx]
        start = view.get("byteOffset", 0)
        return bin_chunk[start : start + view["byteLength"]]
    except (KeyError, IndexError, TypeError):
        return b""


def detect_tex_dangling(doc, bin_chunk, glb_dir):
    """贴图缺失：doc 引用 image 但来源悬挂（判「引用悬挂」）。

    悬挂口径：bufferView 指向段缺失/越界或二进制段为空；data URI 解不开
    或解出零字节；外链文件不存在或零字节；既无 bufferView 也无 uri。

    confidence 恒 1.0（引用悬挂为确定性判读，不含启发式成分，公式写死）。
    """
    images = doc.get("images", [])
    dangling = []
    for idx, image in enumerate(images):
        label = image.get("name") or f"贴图{idx}"
        if "bufferView" in image:
            if not _view_bytes(doc, bin_chunk, image["bufferView"]):
                dangling.append(f"{label} bufferView 指向的二进制段缺失或越界")
            continue
        uri = image.get("uri", "")
        if uri.startswith("data:"):
            try:
                raw = base64.b64decode(uri.split(",", 1)[1])
            except (ValueError, IndexError):
                raw = b""
            if not raw:
                dangling.append(f"{label} data URI 无法解出有效字节")
        elif uri:
            external = Path(glb_dir) / uri
            if not external.exists() or external.stat().st_size == 0:
                dangling.append(f"{label} 外链文件 {uri} 缺失或零字节")
        else:
            dangling.append(f"{label} 无 bufferView 也无 uri，引用悬挂")
    if not dangling:
        return None
    confidence = 1.0
    return _finding(
        ITEM_TEX_MISSING,
        "ai-texture-dangling",
        "；".join(dangling) + f"（confidence {confidence:.2f}）",
        confidence,
    )


def run(doc, bin_chunk, glb_dir=None):
    """四检测器顺序执行；单项解析异常即跳过（不误报不中断）。"""
    findings = []
    for maker in (
        lambda: detect_degenerate(doc, bin_chunk),
        lambda: detect_nonmanifold(doc, bin_chunk),
        lambda: detect_overcount(doc),
        lambda: detect_tex_dangling(doc, bin_chunk, glb_dir),
    ):
        try:
            finding = maker()
        except (KeyError, IndexError, struct.error, TypeError, ValueError):
            finding = None
        if finding:
            findings.append(finding)
    return findings
