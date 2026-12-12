# w3d-asset-pipeline — Web 3D Asset Pipeline Tools

English | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md)

Bound case repository of *Web 3D Asset Engineering*: a five-piece set — asset alignment check, compression pipeline, red-line checkup, dual-engine quality gate, and build pipeline — each runnable independently and ready to plug into team CI. This repo is a standalone case repository (governed under xr-code-suite, delivered as frozen tags); for binding to book chapters, see the chapter numbers annotated on each component.

## Component Overview

| Component | Chapter | Role | Exit-code convention |
| :--- | :--- | :--- | :--- |
| `check_alignment.py` | ch08 | Three-item alignment check: axes / units / pivot | 0=all pass (or `--check` not used); 1=any item fails |
| `compress-pipeline/` | ch09 | Baseline generation + four compression modes + quantization stats | Routine build scripts; any failure exits nonzero |
| `asset-check/` | ch11 | Item-by-item verification of quality red lines (face count / naming / texture size / material completeness) | 0=all pass; 1=warning-level only; 2=any blocking-level item |
| `quality-gate/` | ch27 | Dual-engine quality gate: rule engine + AI-assisted checks | 0=all pass; 1=warning-level only; 2=any blocking-level item |
| `build-pipeline/` | ch29 | Four-stage orchestration: commit collection → quality check → compression → verification integration | 0=all four stages pass; 1=warning-level only; 2=any blocking item |

## check_alignment.py — Alignment Check Script (ch08)

Reads one `.glb` file and checks axes, units, and pivot item by item, then gives a verdict (same-source conventions as the comparison table in chapter 8). Zero third-party dependencies: it only parses the JSON chunk of the GLB container, takes the min/max declarations of the POSITION accessor to derive the bounding box, and never reads the binary chunk.

```bash
python check_alignment.py <文件.glb>                     # 打印逐项核对报告
python check_alignment.py <文件.glb> --check             # 严格模式：任一项对不上退出码 1
python check_alignment.py <文件.glb> --expect-height 2.45  # 指定建模基准总高（米），默认 2.45
```

Exit-code convention: `0` = all three items pass (or `--check` not used); `1` = any item fails.

## compress-pipeline — glTF Compression Pipeline (ch09)

Baseline generation, the four compression modes Draco/KTX2/meshopt/combined, and quantization stats — an independently reusable script set of roughly 200 lines. For the command reference, KTX2 dependency notes, and the trade-off matrix data, see `compress-pipeline/README.md`.

## asset-check — Automated Check Script (ch11)

Verifies the four quality red-line dimensions for each glb asset (face count / naming / texture size / material completeness), producing an item-by-item
verdict plus a summarized check report (human-readable text + structured JSON via `--report`). Thresholds are centralized in the configuration block at the
top of the script and can be temporarily overridden via command-line arguments. Zero third-party dependencies: it only parses the GLB container's JSON chunk
and texture header fields (PNG/JPEG); face counts come from accessor declaration counts, without expanding geometry binaries.

```bash
python asset-check/asset_check.py <文件.glb | 目录>        # 逐项判定 + 汇总
python asset-check/asset_check.py <目录> --report 报告.json # 另存结构化检查报告
python asset-check/asset_check.py <目录> --tri-warn 30000 --tri-block 50000 --tex-side 2048
```

Exit-code convention (the interface surface for CI integration): `0` = all pass
(qualified); `1` = warning-level items only (may enter the repo but must be fixed); `2` = any blocking-level item triggered (cannot enter the repo). CI integration only needs the exit code to grade.

> Red-line value notes: the current values of the two face-count lines (warning/blocking) and the per-side texture upper limit were set together with the
> chapter 11 checklist; when team conventions change, only the threshold configuration block at the top of the script needs editing, in one place.

## quality-gate — Dual-Engine Quality Gate (ch27)

A dual engine of the rule engine (driven by the `checks.json` configuration surface) and AI-assisted checks, producing a human-readable report + structured
JSON receipt. For component structure, check-item configuration, and how to extend, see `quality-gate/README.md`.

## build-pipeline — Asset Build Pipeline (ch29)

Four-stage orchestration (commit collection → quality check → compression → verification integration) with zero-rewrite wiring of components: the quality stage calls `asset-check`
and `quality-gate`, the compression stage calls `compress-pipeline`, each via one command and each returning one exit code.
Self-test and drill records are in `build-pipeline/records/`; component documentation is in `build-pipeline/README.md`.

## Companion Book and Chapter Mapping

> When the same case repository is later bound to other books, add a book subsection under this section.

### Book 1, *Web 3D Asset Engineering: Three.js × Blender Full-Chain Pipeline* (Volumes 2–5)

- Manuscript: xr-know-023; code blocks in chapters 8, 9, 11, 27, and 29 anchor to this repo via `source=` markers
- Companion version: `v0.1.0-20261210` (registry frozen tag; the code follows this as the source of truth)

| Chapter | Chapter Title | Corresponding Source Files |
| :--- | :--- | :--- |
| 8 | Coordinate Systems and Unit Alignment | `check_alignment.py` |
| 9 | glTF Specification and Compression | `compress-pipeline/make-baseline.mjs` + `compress-pipeline/compress.mjs` + `compress-pipeline/stats.mjs` |
| 11 | Asset Checkup and Quality Red Lines | `asset-check/asset_check.py` |
| 27 | Case 3: AI Asset Quality-Gate Pipeline | `quality-gate/qg/rules.py` + `quality-gate/qg/ai_assist.py` + `quality-gate/qg/pipeline.py` + `quality-gate/qg/report.py` + `quality-gate/selftest.py` |
| 29 | Automated Build and Release Delivery | `build-pipeline/build_pipeline.py` + `build-pipeline/version_registry.py` + `build-pipeline/fallback_gate.py` + `build-pipeline/test/selftest.py` |
