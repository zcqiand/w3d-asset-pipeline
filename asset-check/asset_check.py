"""asset-check：自动检查脚本，对 glb 资产逐项核验质检红线并输出检查报告。

红线四维（与第 11 章红线 checklist 同表同源，判定口径以该章为准）：
  面数        单件资产三角面数上限：超过警告线触发警告级，超过阻断线触发阻断级；
  命名        文件名、节点名、网格名、材质名统一小写连字符风格（小写字母、数字、
              连字符），违例触发阻断级——命名不统一，自动化检索与批处理无从下手；
  贴图尺寸    单边超过上限触发阻断级；单边不是 2 的幂触发警告级——压缩流水线
              按 2 的幂尺寸处理最稳（第 9 章压缩链产物均为 2 的幂档位）；
  材质完整性  每个网格图元必须挂接有效材质，且基础色通道有值（颜色因子或基础色
              贴图），不达标触发阻断级。

用法：
  python asset_check.py <文件.glb> [<文件.glb> ...]
  python asset_check.py <目录>                        # 扫描目录下全部 glb
  python asset_check.py <目录> --report 报告路径.json  # 另存结构化检查报告
  阈值在下方「阈值配置段」集中维护，可用命令行参数临时覆盖。

退出码约定（CI 接入形态的接口位，后续章节在此接口上收口）：
  0 = 全部红线项通过（合格）；
  1 = 仅触发警告级（可入库须整改）；
  2 = 任一红线项触发阻断级（不可入库）。

零第三方依赖：只解析 GLB 容器的 JSON 段与贴图头字段（PNG/JPEG 定长偏移），
面数取存取器声明计数，不展开几何二进制。第 8 章对齐检查脚本保持独立文件与
原参数面不变，两者可在团队流水线里串联使用。
"""

import argparse
import base64
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 阈值配置段：红线取值集中在此一处，团队按自己的口径调整时只改这里。
# 缺省取值的判定内容、分级与依据见随书 checklist.md，可按团队口径修改。
# ---------------------------------------------------------------------------
THRESHOLDS = {
    "triangles_warn": 30000,  # 三角面数警告线：超过即触发警告级（可入库须整改）
    "triangles_block": 50000,  # 三角面数阻断线：超过即触发阻断级（不可入库）
    "texture_side_block": 2048,  # 贴图单边阻断上限：任一边超过即触发阻断级
}

# 命名风格：小写字母或数字开头，后续只允许小写字母、数字、连字符
NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")

VERDICT_RANK = {"PASS": 0, "WARN": 1, "FAIL": 2}


def parse_glb(path):
    """读 GLB 容器：返回（JSON 文档, 二进制段字节）。

    GLB 布局为 12 字节头 + 若干块，首块恒为 JSON，二进制段跟在后面；
    逐块扫描而不是只看第二块，是为了容忍部分导出器不带二进制段的写法。
    """
    data = Path(path).read_bytes()
    if data[:4] != b"glTF":
        raise ValueError("不是 GLB 文件（魔数不符）")
    if data[16:20] != b"JSON":
        raise ValueError("首块不是 JSON 段")
    json_len = int.from_bytes(data[12:16], "little")
    doc = json.loads(data[20 : 20 + json_len].decode("utf-8"))
    bin_chunk = b""
    off = 20 + json_len
    while off + 8 <= len(data):
        chunk_len = int.from_bytes(data[off : off + 4], "little")
        chunk_type = data[off + 4 : off + 8]
        # 块类型恒 4 字节，"BIN" 末位是填充位（空格或零随导出器而异），按前三字节判
        if chunk_type[:3] == b"BIN":
            bin_chunk = data[off + 8 : off + 8 + chunk_len]
        off += 8 + chunk_len
    return doc, bin_chunk


def image_bytes(doc, image, bin_chunk, glb_dir):
    """取贴图原始字节：内嵌（缓冲区视图）、数据地址、外链文件三种来源都接。"""
    if "bufferView" in image:
        view = doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        return bin_chunk[start : start + view["byteLength"]]
    uri = image.get("uri", "")
    if uri.startswith("data:"):
        return base64.b64decode(uri.split(",", 1)[1])
    if uri:
        external = glb_dir / uri
        if external.exists():
            return external.read_bytes()
    return None


def png_dimensions(buf):
    """PNG 尺寸在文件头定长偏移处：宽在高 16..20、高在 20..24（大端）。"""
    if buf[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return (int.from_bytes(buf[16:20], "big"), int.from_bytes(buf[20:24], "big"))


def jpeg_dimensions(buf):
    """JPEG 尺寸要扫标记段：遇到帧头标记后，高在前宽在后各两字节（大端）。"""
    if buf[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(buf):
        if buf[i] != 0xFF:
            i += 1
            continue
        marker = buf[i + 1]
        # 帧头标记族里混有几个非帧头标记，遇到时按无长度段跳过
        if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        if 0xC0 <= marker <= 0xCF:
            height = int.from_bytes(buf[i + 5 : i + 7], "big")
            width = int.from_bytes(buf[i + 7 : i + 9], "big")
            return (width, height)
        seg_len = int.from_bytes(buf[i + 2 : i + 4], "big")
        i += 2 + seg_len
    return None


def read_dimensions(doc, image, bin_chunk, glb_dir):
    buf = image_bytes(doc, image, bin_chunk, glb_dir)
    if buf is None:
        return None
    return png_dimensions(buf) or jpeg_dimensions(buf)


def is_power_of_two(n):
    return n > 0 and n & (n - 1) == 0


def check_triangles(doc, limit):
    """面数项：三角面数按存取器声明计数（有索引取索引数，无索引取顶点数）。"""
    total = 0
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "indices" in prim:
                count = doc["accessors"][prim["indices"]]["count"]
            else:
                count = doc["accessors"][prim["attributes"]["POSITION"]]["count"]
            total += count // 3
    if total > limit["triangles_block"]:
        return ("FAIL", f"三角面数实测 {total}，超过阻断线 {limit['triangles_block']}")
    if total > limit["triangles_warn"]:
        return (
            "WARN",
            f"三角面数实测 {total}，落在警告区间"
            f"（{limit['triangles_warn']}，{limit['triangles_block']}]，可入库须整改",
        )
    return (
        "PASS",
        f"三角面数实测 {total}（警告线 {limit['triangles_warn']}，"
        f"阻断线 {limit['triangles_block']}）",
    )


def check_naming(doc, stem):
    """命名项：文件名与仓内四类名称统一小写连字符风格，违例即阻断。"""
    names = [("文件名", stem)]
    names += [("节点名", n.get("name", "")) for n in doc.get("nodes", [])]
    names += [("网格名", m.get("name", "")) for m in doc.get("meshes", [])]
    names += [("材质名", m.get("name", "")) for m in doc.get("materials", [])]
    bad = [(kind, name or "(未命名)") for kind, name in names if not NAME_PATTERN.match(name or "")]
    if bad:
        listed = "、".join(f"{kind}「{name}」" for kind, name in bad)
        return ("FAIL", f"{len(bad)} 个名称不合小写连字符风格：{listed}")
    return ("PASS", f"文件名与节点/网格/材质共 {len(names)} 个名称均符合小写连字符风格")


def check_textures(doc, bin_chunk, glb_dir, limit):
    """贴图尺寸项：逐张贴图读尺寸，超上限为阻断，非 2 的幂为警告。"""
    images = doc.get("images", [])
    if not images:
        return ("PASS", "资产无贴图，本项无对象可核（视为通过）")
    fails, warns, details = [], [], []
    for idx, image in enumerate(images):
        size = read_dimensions(doc, image, bin_chunk, glb_dir)
        label = image.get("name") or f"贴图{idx}"
        if size is None:
            warns.append(label)
            details.append(f"{label} 无法读出尺寸（仅支持 PNG/JPEG 头解析）")
            continue
        width, height = size
        if max(width, height) > limit["texture_side_block"]:
            fails.append(f"{label} {width}×{height} 单边超过上限 {limit['texture_side_block']}")
        elif not (is_power_of_two(width) and is_power_of_two(height)):
            warns.append(f"{label} {width}×{height} 边长不是 2 的幂")
        else:
            details.append(f"{label} {width}×{height}")
    if fails:
        return ("FAIL", "；".join(fails))
    if warns:
        return ("WARN", "；".join(warns))
    return ("PASS", "；".join(details))


def check_materials(doc):
    """材质完整性项：每个网格图元须挂接有效材质，且基础色通道有值。

    判的是「完整性」正向口径：挂接了材质、基础色因子或基础色贴图至少有一项，
    即视为完整；缺挂接或通道全空均记不达标。
    """
    materials = doc.get("materials", [])
    total, bad = 0, []
    for mesh in doc.get("meshes", []):
        for p_idx, prim in enumerate(mesh.get("primitives", [])):
            total += 1
            mat = materials[prim["material"]] if "material" in prim else None
            if mat is None:
                bad.append(f"{mesh.get('name', '?')} 第 {p_idx} 个图元未挂接材质")
                continue
            pbr = mat.get("pbrMetallicRoughness", {})
            if "baseColorTexture" not in pbr and "baseColorFactor" not in pbr:
                bad.append(f"{mesh.get('name', '?')} 第 {p_idx} 个图元基础色通道为空")
    if bad:
        return ("FAIL", f"{len(bad)}/{total} 个网格图元材质完整性不达标：" + "；".join(bad))
    return ("PASS", f"{total} 个网格图元全部挂接有效材质且基础色通道有值")


def worst(verdicts):
    rank = max(VERDICT_RANK[v] for v, _ in verdicts)
    return {0: "PASS", 1: "WARN", 2: "FAIL"}[rank]


def check_file(path, limit):
    """单文件全量核验：返回（文件级判定, 逐项判定列表）。"""
    try:
        doc, bin_chunk = parse_glb(path)
    except (ValueError, KeyError, IndexError, json.JSONDecodeError) as exc:
        return "FAIL", [
            {"item": "容器解析", "verdict": "FAIL", "detail": f"无法解析 GLB 容器：{exc}"}
        ]
    items = [{"item": "面数", "verdict": v, "detail": d} for v, d in [check_triangles(doc, limit)]]
    items.append(
        dict(
            zip(
                ("item", "verdict", "detail"),
                ("命名", *check_naming(doc, Path(path).stem)),
                strict=False,
            )
        )
    )
    items.append(
        dict(
            zip(
                ("item", "verdict", "detail"),
                ("贴图尺寸", *check_textures(doc, bin_chunk, Path(path).parent, limit)),
                strict=False,
            )
        )
    )
    items.append(
        dict(
            zip(("item", "verdict", "detail"), ("材质完整性", *check_materials(doc)), strict=False)
        )
    )
    file_verdict = worst([(it["verdict"], it) for it in items])
    return file_verdict, items


VERDICT_LABEL = {
    "PASS": "合格（零阻断零警告）",
    "WARN": "警告级（可入库须整改）",
    "FAIL": "阻断级（不可入库）",
}


def print_file_report(fname, file_verdict, items):
    print(f"[{fname}]")
    for it in items:
        print(f"  {it['item']:<6} {it['verdict']:<4} —— {it['detail']}")
    print(f"  判定：{VERDICT_LABEL[file_verdict]}")


def main():
    parser = argparse.ArgumentParser(
        prog="asset-check",
        description="自动检查脚本：逐项核验质检红线（面数/命名/贴图尺寸/材质完整性），"
        "输出检查报告。CI 接入形态：看退出码即可判级。",
        epilog="退出码约定：0=全部通过；1=仅警告级；2=任一阻断级。",
    )
    parser.add_argument("paths", nargs="+", help="待核验的 .glb 文件或目录（目录则扫描全部 glb）")
    parser.add_argument(
        "--report", metavar="JSON路径", default=None, help="将结构化检查报告写入该文件"
    )
    parser.add_argument(
        "--tri-warn",
        type=int,
        default=THRESHOLDS["triangles_warn"],
        help="三角面数警告线（缺省取阈值配置段取值）",
    )
    parser.add_argument(
        "--tri-block",
        type=int,
        default=THRESHOLDS["triangles_block"],
        help="三角面数阻断线（缺省取阈值配置段取值）",
    )
    parser.add_argument(
        "--tex-side",
        type=int,
        default=THRESHOLDS["texture_side_block"],
        help="贴图单边阻断上限（缺省取阈值配置段取值）",
    )
    args = parser.parse_args()
    limit = {
        "triangles_warn": args.tri_warn,
        "triangles_block": args.tri_block,
        "texture_side_block": args.tex_side,
    }

    files = []
    for raw in args.paths:
        p = Path(raw)
        if p.is_dir():
            files += sorted(p.rglob("*.glb"))
        else:
            files.append(p)
    if not files:
        parser.error("没有找到待核验的 glb 文件")

    report = {
        "tool": "asset-check",
        "purpose": "质检红线核验（面数/命名/贴图尺寸/材质完整性）",
        "thresholds": limit,
        "files": [],
        "summary": {},
    }
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    for path in files:
        file_verdict, items = check_file(path, limit)
        counts[file_verdict] += 1
        report["files"].append(
            {
                "file": str(path).replace("\\", "/"),
                "verdict": file_verdict,
                "verdict_label": VERDICT_LABEL[file_verdict],
                "items": items,
            }
        )
        print_file_report(path.name, file_verdict, items)

    if counts["FAIL"]:
        exit_code = 2
    elif counts["WARN"]:
        exit_code = 1
    else:
        exit_code = 0
    report["summary"] = {
        "total": len(files),
        "pass": counts["PASS"],
        "warn": counts["WARN"],
        "fail": counts["FAIL"],
        "exit_code": exit_code,
    }
    print(
        f"\n汇总：共 {len(files)} 件，合格 {counts['PASS']}，"
        f"警告级 {counts['WARN']}，阻断级 {counts['FAIL']}；退出码 {exit_code}"
    )

    if args.report:
        Path(args.report).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"检查报告已写入 {args.report}")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
