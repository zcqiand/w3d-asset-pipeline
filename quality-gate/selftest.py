"""自测：构造最小 GLB 资产，验证规则引擎四类检查项与 AI 辅助引擎四检测器
各有一过一不过案例，集成流水线双引擎全跑并核对报告 AI 段，报告双件落盘，
退出码制式 0（全过）/ 2（任一不过）。
"""

import json
import shutil
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qg import ai_assist, pipeline, rules  # noqa: E402

_RESULTS = []


def expect(name, condition, detail=""):
    _RESULTS.append((name, bool(condition), detail))
    print(
        f"[{'PASS' if condition else 'FAIL'}] {name}"
        + (f" —— {detail}" if detail and not condition else "")
    )


def build_glb(path, doc, bin_chunk=b""):
    """最小 GLB 容器：12 字节头 + JSON 块 + 可选二进制块。"""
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
    """最小 PNG 头（含 IHDR 宽高），够尺寸读取用。"""
    ihdr = (
        (13).to_bytes(4, "big")
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x06\x00\x00\x00"
    )
    return b"\x89PNG\r\n\x1a\n" + ihdr + b"\x00\x00\x00\x00IEND"


def verdict_of(rep, fname, check_id):
    for f in rep["files"]:
        if Path(f["file"]).name == fname:
            for it in f["items"]:
                if it["id"] == check_id:
                    return it["verdict"]
    return "(缺项)"


def pack_geometry(indices, positions):
    """带二进制几何的最小规则全过文档：索引 uint32 + 顶点 float32。"""
    idx_bytes = b"".join(struct.pack("<I", i) for i in indices)
    pos_bytes = b"".join(struct.pack("<fff", *p) for p in positions)
    bin_chunk = idx_bytes + pos_bytes
    doc = {
        "asset": {"version": "2.0"},
        "nodes": [{"name": "ai-root"}],
        "meshes": [
            {
                "name": "ai-mesh",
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
            {"name": "ai-material", "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}}
        ],
    }
    return doc, bin_chunk


def main():
    tmp = Path(tempfile.mkdtemp(prefix="qg-selftest-"))
    try:
        good = {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "root"}],
            "meshes": [
                {
                    "name": "crate-mesh",
                    "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}],
                }
            ],
            "accessors": [{"count": 4, "type": "VEC3"}, {"count": 6, "type": "SCALAR"}],
            "materials": [
                {
                    "name": "crate-material",
                    "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1.0]},
                }
            ],
            "images": [{"name": "crate-albedo", "uri": "crate-albedo.png"}],
        }
        (tmp / "crate-albedo.png").write_bytes(png_bytes(256, 256))
        build_glb(tmp / "good.glb", good)

        bad = {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "Root Node"}],
            "meshes": [
                {"name": "wall-mesh", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}
            ],
            "accessors": [{"count": 4, "type": "VEC3"}, {"count": 150003, "type": "SCALAR"}],
            "materials": [
                {"name": "wall-material", "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}}
            ],
            "images": [{"name": "wall-albedo", "uri": "wall-albedo.png"}],
        }
        (tmp / "wall-albedo.png").write_bytes(png_bytes(4096, 2048))
        build_glb(tmp / "bad.glb", bad)

        warn = {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "prop-root"}],
            "meshes": [
                {
                    "name": "prop-mesh",
                    "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}],
                }
            ],
            "accessors": [{"count": 4, "type": "VEC3"}, {"count": 6, "type": "SCALAR"}],
            "materials": [
                {"name": "prop-material", "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}}
            ],
            "images": [{"name": "prop-albedo", "uri": "prop-albedo.png"}],
        }
        (tmp / "prop-albedo.png").write_bytes(png_bytes(512, 510))
        build_glb(tmp / "warn.glb", warn)

        out_base = tmp / "report"
        rep, json_path, md_path, code = pipeline.run_pipeline(
            [str(tmp / "good.glb"), str(tmp / "bad.glb"), str(tmp / "warn.glb")], out_base=out_base
        )

        # 四类检查项各一过（good.glb）一不过（bad.glb），warn.glb 验警告级
        for cid in ("triangles", "naming", "textures", "materials"):
            expect(f"pass-case:{cid}", verdict_of(rep, "good.glb", cid) == "PASS")
            expect(f"fail-case:{cid}", verdict_of(rep, "bad.glb", cid) == "FAIL")
        expect("warn-case:textures", verdict_of(rep, "warn.glb", "textures") == "WARN")
        expect("file-verdict:good", rep["files"][0]["verdict"] == "PASS")
        expect("file-verdict:bad", rep["files"][1]["verdict"] == "FAIL")
        expect("file-verdict:warn", rep["files"][2]["verdict"] == "WARN")
        expect("exit-code", code == 2, f"实测 {code}")
        expect("report-json", json_path is not None and json_path.exists())
        expect("report-md", md_path is not None and md_path.exists())

        cfg = rules.load_config()
        expect("ai-hook-disabled", pipeline.run_ai_checks({}, b"", None, cfg) == [])

        # ---- AI 引擎检测器正反例（直接调 ai_assist.run）----
        quad_doc, quad_bin = pack_geometry(
            [0, 1, 2, 0, 2, 3], [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        )
        expect("ai-clean-quad", ai_assist.run(quad_doc, quad_bin, tmp) == [])

        degen_doc, degen_bin = pack_geometry([0, 0, 1, 0, 1, 2], [(0, 0, 0), (1, 0, 0), (0, 1, 0)])
        degen_hit = next(
            (f for f in ai_assist.run(degen_doc, degen_bin, tmp) if f["item"] == "破面"), None
        )
        expect("ai-degenerate-finding", degen_hit is not None and degen_hit["verdict"] == "SUSPECT")
        expect(
            "ai-degenerate-confidence",
            degen_hit is not None and "confidence" in degen_hit["detail"],
        )

        nm_doc, nm_bin = pack_geometry(
            [0, 1, 2, 0, 1, 3, 0, 1, 4], [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)]
        )
        nm_hit = next(
            (f for f in ai_assist.run(nm_doc, nm_bin, tmp) if f["item"] == "非流形"), None
        )
        expect("ai-nonmanifold-finding", nm_hit is not None)

        dang_doc = {
            "asset": {"version": "2.0"},
            "images": [{"name": "ghost-albedo", "uri": "ghost-albedo.png"}],
        }
        dang_findings = ai_assist.run(dang_doc, b"", tmp)
        expect(
            "ai-tex-dangling-finding",
            len(dang_findings) == 1 and dang_findings[0]["item"] == "贴图缺失",
        )
        (tmp / "ghost-albedo.png").write_bytes(png_bytes(64, 64))
        expect("ai-tex-dangling-clean", ai_assist.run(dang_doc, b"", tmp) == [])

        def band_doc(count):
            return {
                "asset": {"version": "2.0"},
                "nodes": [{"name": "band-root"}],
                "meshes": [
                    {
                        "name": "band-mesh",
                        "primitives": [
                            {"attributes": {"POSITION": 0}, "indices": 1, "material": 0}
                        ],
                    }
                ],
                "accessors": [{"count": 4, "type": "VEC3"}, {"count": count, "type": "SCALAR"}],
                "materials": [
                    {
                        "name": "band-material",
                        "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]},
                    }
                ],
            }

        band_findings = ai_assist.run(band_doc(96000), b"", tmp)
        expect(
            "ai-facecount-band", len(band_findings) == 1 and band_findings[0]["item"] == "面数超标"
        )
        expect("ai-facecount-clean", ai_assist.run(band_doc(6), b"", tmp) == [])

        all_findings = [degen_hit, nm_hit] + dang_findings + band_findings
        expect("ai-verdict-suspect-only", all(f["verdict"] == "SUSPECT" for f in all_findings))
        expect(
            "ai-item-names-closed-set",
            {f["item"] for f in all_findings} <= {"破面", "非流形", "面数超标", "贴图缺失"},
        )
        expect(
            "ai-suggest-refinement-mapped",
            all(f["suggest"] == ai_assist.AI_REFINEMENT_MAPPING[f["item"]] for f in all_findings),
        )

        # ---- 集成流水线双引擎全跑：AI 开关开启 ----
        ai_cfg = json.loads(json.dumps(rules.load_config()))
        ai_cfg["engine"]["ai_engine"]["enabled"] = True
        ai_cfg_path = tmp / "checks-ai.json"
        ai_cfg_path.write_text(json.dumps(ai_cfg, ensure_ascii=False), encoding="utf-8")

        ai_good_doc, ai_good_bin = pack_geometry(
            [0, 1, 2, 0, 1, 3], [(0, 0, 0), (1, 0, 0), (2, 0, 0), (0, 1, 0)]
        )
        build_glb(tmp / "ai-good.glb", ai_good_doc, ai_good_bin)
        ai_dang_doc, ai_dang_bin = pack_geometry([0, 1, 2], [(0, 0, 0), (1, 0, 0), (0, 1, 0)])
        ai_dang_doc["images"] = [{"name": "ghost-map", "uri": "ghost-map.png"}]
        build_glb(tmp / "ai-dang.glb", ai_dang_doc, ai_dang_bin)

        rep_ai, _j, m_ai, code_ai = pipeline.run_pipeline(
            [str(tmp / "ai-good.glb"), str(tmp / "ai-dang.glb")],
            config_path=ai_cfg_path,
            out_base=tmp / "report-ai",
        )
        expect(
            "integration-ai-degenerate-item",
            [it["item"] for it in rep_ai["files"][0]["items"] if it["verdict"] == "SUSPECT"]
            == ["破面"],
        )
        expect(
            "integration-file-verdict-unaffected",
            rep_ai["files"][0]["verdict"] == "PASS" and code_ai == 1,
        )
        expect(
            "integration-ai-dangling-item",
            any(it["item"] == "贴图缺失" for it in rep_ai["files"][1]["items"]),
        )
        expect(
            "integration-rule-warn-coexists",
            verdict_of(rep_ai, "ai-dang.glb", "textures") == "WARN",
        )
        expect(
            "integration-report-schema-unchanged",
            all(
                set(it) == {"item", "id", "verdict", "reading", "suggest"}
                for f in rep_ai["files"]
                for it in f["items"]
            ),
        )
        expect(
            "integration-report-md-ai-section",
            m_ai is not None
            and "破面" in m_ai.read_text(encoding="utf-8")
            and "SUSPECT" in m_ai.read_text(encoding="utf-8"),
        )

        # 缺省配置（AI 关）不产出 AI 项
        rep_off, _j2, _m2, _c2 = pipeline.run_pipeline(
            [str(tmp / "ai-good.glb")], out_base=tmp / "report-off"
        )
        expect(
            "integration-default-disabled",
            all(it["verdict"] != "SUSPECT" for f in rep_off["files"] for it in f["items"]),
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
