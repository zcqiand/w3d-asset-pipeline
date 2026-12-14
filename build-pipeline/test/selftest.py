"""自测：build-pipeline 分段编排断言 + 拦截路径断言。

构造极简 GLB 资产与故意缺陷资产，逐段验证四段编排；拦截路径断言
（缺陷资产走门禁阻断、压缩段不执行）为 CI 门禁演示面。退出码制式：
0（全过）/ 2（任一不过），沿 quality-gate selftest 同款制式。

双轨校验正样本两路：合成词面齐备产物（确定性）+ ch22 模板实物
（templates/ch22-webgpu-dual/web/src，随仓收编，只读不碰）。
"""

import json
import shutil
import struct
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REPO = BASE.parent
CH22_SRC = BASE / "templates" / "ch22-webgpu-dual" / "web" / "src"

sys.path.insert(0, str(BASE))
from build_pipeline import (  # noqa: E402
    run_pipeline,
    stage_compress,
    stage_quality,
    stage_submit,
    stage_verify,
)
from fallback_gate import verify_dual_track  # noqa: E402
from version_registry import (  # noqa: E402
    fingerprint,
    register_version,
    verify_against,
)

_RESULTS = []


def expect(name, condition, detail=""):
    _RESULTS.append((name, bool(condition), detail))
    print(
        f"[{'PASS' if condition else 'FAIL'}] {name}"
        + (f" —— {detail}" if detail and not condition else "")
    )


def build_glb(path, doc, bin_chunk=b""):
    """极简 GLB 容器：12 字节头 + JSON 块 + 可选二进制块。"""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    js = json.dumps(doc, ensure_ascii=False).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    bins = bin_chunk + b"\x00" * ((4 - len(bin_chunk) % 4) % 4)
    total = 12 + 8 + len(js) + (8 + len(bins) if bins else 0)
    out = b"glTF" + (2).to_bytes(4, "little") + total.to_bytes(4, "little")
    out += len(js).to_bytes(4, "little") + b"JSON" + js
    if bins:
        out += len(bins).to_bytes(4, "little") + b"BIN\x00" + bins
    path.write_bytes(out)


def png_bytes(width, height):
    """极简 PNG 头（含 IHDR 宽高），够尺寸读取用。"""
    ihdr = (
        (13).to_bytes(4, "big")
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x06\x00\x00\x00"
    )
    return b"\x89PNG\r\n\x1a\n" + ihdr + b"\x00\x00\x00\x00IEND"


def pack_geometry(indices, positions):
    """带真实二进制几何的极简文档：索引 uint32 + 顶点 float32。

    压缩段走 gltf-transform 全量读（会展开几何二进制），样本须带
    可读的 bufferViews / buffers，不能只满足 JSON 级红线核验。
    """
    idx_bytes = b"".join(struct.pack("<I", i) for i in indices)
    pos_bytes = b"".join(struct.pack("<fff", *p) for p in positions)
    bin_chunk = idx_bytes + pos_bytes
    doc = {
        "asset": {"version": "2.0"},
        "nodes": [{"name": "crate-root"}],
        "meshes": [
            {
                "name": "crate-mesh",
                "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}],
            }
        ],
        "accessors": [
            {"count": len(positions), "type": "VEC3", "componentType": 5126, "bufferView": 1},
            {"count": len(indices), "type": "SCALAR", "componentType": 5125, "bufferView": 0},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(idx_bytes)},
            {"buffer": 0, "byteOffset": len(idx_bytes), "byteLength": len(pos_bytes)},
        ],
        "buffers": [{"byteLength": len(bin_chunk)}],
        "materials": [
            {
                "name": "crate-material",
                "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1.0]},
            }
        ],
        "images": [{"name": "crate-albedo", "uri": "crate-albedo.png"}],
    }
    return doc, bin_chunk


def write_good_asset(path):
    """全过样本：命名小写连字符、面数低、贴图 2 的幂、材质完整、几何可读。"""
    doc, bin_chunk = pack_geometry([0, 1, 2, 0, 2, 3], [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])
    path.parent.mkdir(parents=True, exist_ok=True)
    (path.parent / "crate-albedo.png").write_bytes(png_bytes(256, 256))
    build_glb(Path(path), doc, bin_chunk)


def write_bad_asset(path):
    """故意缺陷样本：节点名不合小写连字符风格（命名红线触发阻断级）。"""
    doc = {
        "asset": {"version": "2.0"},
        "nodes": [{"name": "Bad Node"}],
        "meshes": [
            {
                "name": "wall-mesh",
                "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}],
            }
        ],
        "accessors": [{"count": 4, "type": "VEC3"}, {"count": 6, "type": "SCALAR"}],
        "materials": [
            {"name": "wall-material", "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}}
        ],
    }
    build_glb(Path(path), doc)


DUAL_BUNDLE = """// 双轨校验正样本：词面齐备
// 回退开关：增强轨 webgpu / 基线轨 webgl2
export function attachFallbackSwitch(entry, options) {
  const adapter = await navigator.gpu.requestAdapter();
  const track = adapter ? 'webgpu' : 'webgl2';
  return entry(track);
}
"""

DUAL_BUNDLE_DEFECT = """// 双轨校验反样本：开关词面与模板接入名均缺失
export function pick(entry) {
  const adapter = await navigator.gpu.requestAdapter();
  return entry(adapter ? 'webgpu' : 'webgl2');
}
"""


def main():
    tmp = Path(tempfile.mkdtemp(prefix="bp-selftest-"))
    try:
        good = tmp / "assets" / "crate.glb"
        bad = tmp / "defect" / "wall.glb"
        write_good_asset(good)
        write_bad_asset(bad)

        # ---- ① 提交收集 ----
        queue, r1 = stage_submit([good, bad], "v1")
        expect("submit-queued", r1["queued"] == 2 and len(queue) == 2)
        expect("submit-fields", all(q["path"] and q["version"] == "v1" for q in queue))
        expect("submit-dir-scan", stage_submit([tmp / "assets"], "v1")[1]["queued"] == 1)
        _, r_miss = stage_submit([tmp / "ghost.glb"], "v1")
        expect("submit-missing-blocking", r_miss["blocking"] and len(r_miss["missing"]) == 1)

        # ---- ② 质检段：正样本双组件全过 ----
        q_out = tmp / "runs" / "q-good"
        q_out.mkdir(parents=True)
        code, rq = stage_quality([{"path": str(good), "version": "v1"}], q_out)
        expect("quality-good-asset-check", rq["asset_check_exit"] == 0)
        expect("quality-good-quality-gate", rq["quality_gate_exit"] == 0)
        expect("quality-good-stage", code == 0 and not rq["blocking"])

        # ---- ② 质检段：缺陷样本走拦截路径 ----
        q_bad = tmp / "runs" / "q-bad"
        q_bad.mkdir(parents=True)
        code_bad, rb = stage_quality(
            [{"path": str(good), "version": "v1"}, {"path": str(bad), "version": "v1"}], q_bad
        )
        expect("quality-bad-asset-check-2", rb["asset_check_exit"] == 2)
        expect("quality-bad-quality-gate-2", rb["quality_gate_exit"] == 2)
        expect("quality-bad-blocking", code_bad == 2 and rb["blocking"])

        # ---- 全链拦截：缺陷资产阻断，压缩段不执行 ----
        inter_out = tmp / "runs" / "intercept"
        receipt_bad = run_pipeline([bad], "v1", out_dir=inter_out)
        stages = {r["stage"]: r for r in receipt_bad["stages"]}
        expect("intercept-exit-2", receipt_bad["exit_code"] == 2)
        expect("intercept-receipt-file", (inter_out / "pipeline-receipt.json").exists())
        expect("intercept-compress-skipped", stages["compress"].get("skipped") is True)
        expect("intercept-no-artifacts", receipt_bad["artifacts"] == [])

        # ---- ③ 压缩段：compress-pipeline 参数面接入（baseline 档） ----
        c_out = tmp / "runs" / "compress"
        c_out.mkdir(parents=True)
        rc = stage_compress([{"path": str(good), "version": "v1"}], "baseline")
        expect("compress-no-failure", rc["failures"] == [], str(rc["failures"]))
        expect(
            "compress-artifact-produced",
            len(rc["artifacts"]) == 1
            and Path(rc["artifacts"][0]["artifact"]).exists()
            and rc["artifacts"][0]["scheme"] == "baseline",
        )
        expect("compress-stage-exit", rc["stage_exit"] == 0)

        # ---- ④ 版本回归校验：变更前后核对 + 版本登记 ----
        reg = tmp / "registry.json"
        fp_a = {str(good): fingerprint(good)}
        reg_result = verify_against(fp_a, fp_a)
        expect(
            "regression-unchanged",
            reg_result["unchanged"] == [str(good)] and not reg_result["changed"],
        )
        mutated = tmp / "assets" / "crate-v2.glb"
        mutated.write_bytes(good.read_bytes() + b"\x00")
        reg_result = verify_against(fp_a, {str(mutated): fingerprint(mutated)})
        expect(
            "regression-changed-added",
            reg_result["added"] == [str(mutated)] and not reg_result["changed"],
        )
        record = register_version(reg, "v1", fp_a, gate={"stage": "verify"})
        expect(
            "registry-version-recorded",
            record["version"] == "v1"
            and json.loads(reg.read_text(encoding="utf-8"))["records"][-1]["version"] == "v1",
        )

        # ---- ④ 回退开关双轨校验：词面同形正反例 + ch22 模板实物 ----
        bundle_ok = tmp / "dist-ok" / "bundle.js"
        bundle_ok.parent.mkdir(parents=True)
        bundle_ok.write_text(DUAL_BUNDLE, encoding="utf-8")
        dual_ok = verify_dual_track(bundle_ok.parent)
        expect("dualtrack-pass", dual_ok["passed"] and not dual_ok["findings"])
        bundle_bad = tmp / "dist-bad" / "bundle.js"
        bundle_bad.parent.mkdir(parents=True)
        bundle_bad.write_text(DUAL_BUNDLE_DEFECT, encoding="utf-8")
        dual_bad = verify_dual_track(bundle_bad.parent)
        expect(
            "dualtrack-defect-blocked",
            not dual_bad["passed"] and any("回退开关" in f for f in dual_bad["findings"]),
        )
        expect("ch22-template-exists", CH22_SRC.exists())
        dual_tpl = verify_dual_track(CH22_SRC)
        expect("dualtrack-ch22-template-pass", dual_tpl["passed"], str(dual_tpl["findings"]))

        # ---- 全链正样本：四段全过，统一退出码 0 ----
        happy_out = tmp / "runs" / "happy"
        reg2 = tmp / "registry-happy.json"
        receipt_ok = run_pipeline(
            [good], "v1", registry_path=reg2, dist_dir=bundle_ok.parent, out_dir=happy_out
        )
        expect("happy-exit-0", receipt_ok["exit_code"] == 0, str(receipt_ok["stages"]))
        expect("happy-manifest-file", (happy_out / "artifact-manifest.json").exists())
        stages_ok = {r["stage"]: r for r in receipt_ok["stages"]}
        expect(
            "happy-four-stages-executed",
            all(
                not stages_ok[s].get("skipped") for s in ("submit", "quality", "compress", "verify")
            ),
        )
        expect(
            "happy-version-registered",
            stages_ok["verify"]["version_registered"]
            and len(json.loads(reg2.read_text(encoding="utf-8"))["records"]) == 1,
        )
        expect("happy-dual-track-in-manifest", stages_ok["verify"]["dual_track"]["passed"] is True)

        # ---- 登记文件回路：编排层写登记 → 再读比对（防单测直驱绕过文件回路）----
        v_out = tmp / "runs" / "verify-loop"
        v_out.mkdir(parents=True)
        v_reg = tmp / "registry-loop.json"
        vq = [{"path": str(good), "version": "v1"}]
        m_v1 = stage_verify(vq, [], v_out, v_reg, None)
        expect(
            "loopback-first-build-added",
            m_v1["regression"]["added"] == [str(good)] and not m_v1["regression"]["changed"],
            str(m_v1["regression"]),
        )
        m_v2 = stage_verify(vq, [], v_out, v_reg, None)
        expect(
            "loopback-second-round-unchanged",
            m_v2["regression"]["unchanged"] == [str(good)]
            and m_v2["regression"]["added"] == []
            and m_v2["regression"]["changed"] == [],
            str(m_v2["regression"]),
        )
        expect(
            "loopback-registry-appended",
            len(json.loads(v_reg.read_text(encoding="utf-8"))["records"]) == 2,
        )

        # ---- 全链第二轮：同登记文件复跑，上一条记录作基准判 unchanged ----
        happy_out2 = tmp / "runs" / "happy-round2"
        receipt_ok2 = run_pipeline(
            [good], "v2", registry_path=reg2, dist_dir=bundle_ok.parent, out_dir=happy_out2
        )
        stages_ok2 = {r["stage"]: r for r in receipt_ok2["stages"]}
        reg2_r = stages_ok2["verify"]["regression"]
        expect(
            "loopback-pipeline-second-round",
            receipt_ok2["exit_code"] == 0
            and str(good) in reg2_r["unchanged"]
            and reg2_r["added"] == [],
            str(reg2_r),
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    bad_results = [r for r in _RESULTS if not r[1]]
    print(
        f"\n自测用例 {len(_RESULTS)} 项，通过 {len(_RESULTS) - len(bad_results)}"
        f"，不过 {len(bad_results)}"
    )
    sys.exit(2 if bad_results else 0)


if __name__ == "__main__":
    main()
