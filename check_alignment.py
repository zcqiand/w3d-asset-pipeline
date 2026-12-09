# -*- coding: utf-8 -*-
"""对齐检查脚本：读一份 .glb，对轴向、单位、Pivot 三项逐一核对并给出结论。

用法：
  python check_alignment.py <文件.glb> [--expect-height 2.45] [--check]
  --check 严格模式：三项全对上退出码 0，任一对不上退出码 1（可接团队流水线）；
  缺省仅打印逐项报告，退出码恒为 0。

三项核对口径（与第 8 章对照表同源）：
  轴向   glTF 约定 Y-up（纵轴指派给 y）：包围盒最长边应立在 Y 上；
         最长边落在 Z 上，说明导出时没做纵轴转换，加载后即躺倒 90 度。
  单位   glTF 以米计量：实测总高应与建模基准（--expect-height，默认 2.45 米）
         吻合；相差 100 倍量级即缩小 100 倍，同时报出节点缩放系数作佐证。
  Pivot  根节点原点应贴在包围盒底面中心（门底中点一类落地点）：
         偏移过大说明原点没归零，加载后需手工挪回场景。

零第三方依赖：只解析 GLB 容器里的 JSON 段，取 POSITION 存取器的
min/max 声明推包围盒（glTF 导出器对 POSITION 必写 min/max），不读二进制段。
第 11 章的检查脚本体系将收编本脚本，接口面（参数与退出码）保持稳定。
"""
import argparse
import json
import math
import struct
import sys

PIVOT_TOLERANCE = 0.02      # 原点与底面中心的允许偏移（米）
SCALE_TOLERANCE = 0.02      # 总高与基准值的允许相对偏差
AXIS_NAMES = ("x", "y", "z")


def read_gltf_json(path):
    """读 GLB 容器的 JSON 段：12 字节头 + 长度/类型声明的第 0 块即 JSON。"""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"glTF":
        raise ValueError(f"{path} 不是 GLB 文件（魔数不符）")
    chunk_length = struct.unpack("<I", data[12:16])[0]
    chunk_type = data[16:20]
    if chunk_type != b"JSON":
        raise ValueError(f"{path} 首块不是 JSON 段")
    return json.loads(data[20:20 + chunk_length].decode("utf-8"))


def trs_matrix(node):
    """节点 TRS 合成 4x4 矩阵（列主序，glTF 存储顺序）。"""
    tx, ty, tz = node.get("translation", (0.0, 0.0, 0.0))
    qx, qy, qz, qw = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    sx, sy, sz = node.get("scale", (1.0, 1.0, 1.0))
    # 四元数转 3x3 旋转（标准公式），再按 右乘缩放、左乘平移 组装
    r = [
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
    ]
    return [
        [r[0][0] * sx, r[0][1] * sy, r[0][2] * sz, tx],
        [r[1][0] * sx, r[1][1] * sy, r[1][2] * sz, ty],
        [r[2][0] * sx, r[2][1] * sy, r[2][2] * sz, tz],
        [0.0, 0.0, 0.0, 1.0],
    ]


def mat_mul(a, b):
    """列主序 4x4 乘法：返回 a·b（先施 b 再施 a，父链在外层）。"""
    return [
        [sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)]
        for i in range(4)
    ]


def transform_point(m, p):
    return tuple(m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2] + m[i][3]
                 for i in range(3))


def scene_bounds(doc):
    """遍历场景节点树，合成全局包围盒与根节点信息。

    只用 POSITION 存取器声明的 min/max（导出器必写），不展开二进制段——
    体积开销为零，且对「核对」用途足够精确。
    """
    accessors = doc.get("accessors", [])
    meshes = doc.get("meshes", [])
    scene = doc["scenes"][doc.get("scene", 0)]
    global_min = [math.inf] * 3
    global_max = [-math.inf] * 3
    root_nodes = scene.get("nodes", [])

    def visit(node_index, parent_matrix):
        node = doc["nodes"][node_index]
        matrix = mat_mul(parent_matrix, trs_matrix(node))
        # glTF 节点属性是单数 mesh（直接索引 meshes 数组），不是复数列表
        mesh_index = node.get("mesh")
        if mesh_index is not None:
            for primitive in meshes[mesh_index].get("primitives", ()):
                acc = accessors[primitive["attributes"]["POSITION"]]
                lo = acc.get("min")
                hi = acc.get("max")
                if lo is None or hi is None:
                    continue
                # 包围盒 8 角点全部过节点变换：旋转/缩放在节点上时角点才不漏
                for cx in (lo[0], hi[0]):
                    for cy in (lo[1], hi[1]):
                        for cz in (lo[2], hi[2]):
                            pt = transform_point(matrix, (cx, cy, cz))
                            for i in range(3):
                                global_min[i] = min(global_min[i], pt[i])
                                global_max[i] = max(global_max[i], pt[i])
        for child in node.get("children", ()):
            visit(child, matrix)

    for node_index in root_nodes:
        visit(node_index, [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)])
    if global_min[0] is math.inf:
        raise ValueError("场景内没有带 POSITION min/max 的网格，无法核对")
    return global_min, global_max, root_nodes, doc["nodes"]


def check_item_axis(gmin, gmax):
    """轴向项：最长边应立在 Y 上。"""
    dims = [gmax[i] - gmin[i] for i in range(3)]
    longest = dims.index(max(dims))
    passed = longest == 1
    detail = (f"三边实测 x={dims[0]:.4f} y={dims[1]:.4f} z={dims[2]:.4f}，"
              f"立轴={AXIS_NAMES[longest].upper()}（Y-up 约定下应为 Y）")
    if not passed:
        detail += "——立轴倒在水平方向，加载后即躺倒 90 度"
    return passed, detail


def check_item_unit(gmin, gmax, nodes, expect_height):
    """单位项：实测总高与建模基准吻合，并报节点缩放系数佐证。"""
    dims = [gmax[i] - gmin[i] for i in range(3)]
    passed = abs(dims[1] - expect_height) <= expect_height * SCALE_TOLERANCE
    scales = sorted({round(max(n.get("scale", (1.0, 1.0, 1.0))), 4)
                     for n in nodes if "scale" in n})
    detail = f"沿 Y 量得 {dims[1]:.4f}（预期 {expect_height}）"
    if scales:
        detail += f"；节点缩放系数 {scales}"
    if not passed:
        ratio = max(dims) / expect_height
        detail += f"；最长边与预期之比 {ratio:.4g}——相差 100 倍量级即缩小 100 倍"
    return passed, detail


def check_item_pivot(gmin, gmax, root_nodes, nodes):
    """Pivot 项：根节点原点应贴在包围盒底面中心。"""
    # 多根场景取首根作核对对象（本书产出的资产均为单根）
    root = nodes[root_nodes[0]]
    tx, ty, tz = root.get("translation", (0.0, 0.0, 0.0))
    cx = (gmin[0] + gmax[0]) / 2
    cz = (gmin[2] + gmax[2]) / 2
    offset = math.sqrt((cx - tx) ** 2 + (gmin[1] - ty) ** 2 + (cz - tz) ** 2)
    passed = offset <= PIVOT_TOLERANCE
    detail = (f"根节点原点与包围盒底面中心相距 {offset:.4f}"
              f"（Pivot 应落在落地点，加载后原地贴地）")
    return passed, detail


def main():
    parser = argparse.ArgumentParser(description="glb 资产三对账核对")
    parser.add_argument("glb", help="待核对的 .glb 文件路径")
    parser.add_argument("--expect-height", type=float, default=2.45,
                        help="建模基准总高（米），默认 2.45")
    parser.add_argument("--check", action="store_true",
                        help="严格模式：任一项对不上退出码 1")
    args = parser.parse_args()

    doc = read_gltf_json(args.glb)
    gmin, gmax, root_nodes, nodes = scene_bounds(doc)
    results = [
        ("轴向", *check_item_axis(gmin, gmax)),
        ("单位", *check_item_unit(gmin, gmax, nodes, args.expect_height)),
        ("Pivot", *check_item_pivot(gmin, gmax, root_nodes, nodes)),
    ]
    for item, passed, detail in results:
        print(f"{item}：{'对上' if passed else '对不上'}——{detail}")
    if args.check and not all(p for _, p, _ in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
