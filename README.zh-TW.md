# w3d-asset-pipeline — Web 3D 資產管線工具倉

[English](README.md) | [简体中文](README.zh-CN.md) | 繁體中文 | [日本語](README.ja.md)

《Web 3D 資產工程》繫結案例倉：資產對齊檢查、壓縮流水線、紅線體檢、雙引擎質檢臺、
構建流水線五件套，均可獨立執行、可接團隊 CI。本倉為獨立案例倉（xr-code-suite 治理，
凍結 tag 交付），與書籍章節的繫結關係見各元件標註的章號。

## 元件總覽

| 元件 | 章 | 職能 | 退出碼約定 |
| :--- | :--- | :--- | :--- |
| `check_alignment.py` | ch08 | 軸向/單位/Pivot 三項對齊核對 | 0=全對上（或未用 `--check`）；1=任一項對不上 |
| `compress-pipeline/` | ch09 | 基準件生成 + 四種壓縮 + 量化統計 | 常規構建指令碼，失敗即非零 |
| `asset-check/` | ch11 | 質檢紅線逐項核驗（面數/命名/貼圖尺寸/材質完整性） | 0=全部透過；1=僅警告級；2=任一阻斷級 |
| `quality-gate/` | ch27 | 雙引擎質檢臺：規則引擎 + AI 輔助檢查 | 0=全過；1=僅警告級；2=任一阻斷級 |
| `build-pipeline/` | ch29 | 四段編排：提交收集→質檢→壓縮→校驗整合 | 0=四段全過；1=僅警告級；2=任一阻斷 |

## check_alignment.py — 對齊檢查指令碼（ch08）

讀一份 `.glb`，對軸向、單位、Pivot 三項逐一核對並給出結論（與第 8 章對照表同源口徑）。零第三方依賴：只解析 GLB 容器的 JSON 段，取 POSITION 存取器的 min/max 宣告推包圍盒，不讀二進位制段。

```bash
python check_alignment.py <文件.glb>                     # 打印逐项核对报告
python check_alignment.py <文件.glb> --check             # 严格模式：任一项对不上退出码 1
python check_alignment.py <文件.glb> --expect-height 2.45  # 指定建模基准总高（米），默认 2.45
```

退出碼約定：`0` = 三項全對上（或未用 `--check`）；`1` = 任一項對不上。

## compress-pipeline — glTF 壓縮流水線（ch09）

基準件生成、Draco/KTX2/meshopt/組合四種壓縮與量化統計，約 200 行量級的獨立可複用指令碼集。命令對照、KTX2 依賴說明與取捨矩陣資料面見 `compress-pipeline/README.md`。

## asset-check — 自動檢查指令碼（ch11）

對 glb 資產逐項核驗質檢紅線四維（面數/命名/貼圖尺寸/材質完整性），輸出逐項
判定 + 彙總的檢查報告（可讀文字 + `--report` 結構化 JSON）。閾值集中在指令碼
頂部設定段，可用指令列引數臨時覆蓋。零第三方依賴：只解析 GLB 容器的 JSON 段
與貼圖頭欄位（PNG/JPEG），面數取存取器宣告計數，不展開幾何二進位制。

```bash
python asset-check/asset_check.py <文件.glb | 目录>        # 逐项判定 + 汇总
python asset-check/asset_check.py <目录> --report 报告.json # 另存结构化检查报告
python asset-check/asset_check.py <目录> --tri-warn 30000 --tri-block 50000 --tex-side 2048
```

退出碼約定（CI 接入形態的介面位）：`0` = 全部透過（合格）；`1` = 僅觸發警告級
（可入庫須整改）；`2` = 任一觸發阻斷級（不可入庫）。接 CI 只看退出碼即可判級。

> 紅線取值說明：面數兩線（警告/阻斷）、貼圖單邊上限的當前取值隨第 11 章
> checklist 落定；團隊口徑變化時只改指令碼頂部閾值設定段一處。

## quality-gate — 雙引擎質檢臺（ch27）

規則引擎（`checks.json` 設定面驅動）與 AI 輔助檢查雙引擎，產可讀報告 + 結構化
JSON 回執。元件結構、檢查項設定與擴充套件方式見 `quality-gate/README.md`。

## build-pipeline — 資產構建流水線（ch29）

四段編排（提交收集→質檢→壓縮→校驗整合），元件零改寫接線：質檢段調 `asset-check`
與 `quality-gate`，壓縮段調 `compress-pipeline`，各走一條命令、各回一個退出碼。
自測與演練記錄見 `build-pipeline/records/`，元件說明見 `build-pipeline/README.md`。

## 配套書籍及章節對映

> 同一案例倉後續接入其他書籍時，在此節下新增書籍小節。

### 書一《Web 3D 資產工程：Three.js × Blender 全鏈管線》（卷二—卷五）

- 書稿定位：xr-know-023，第 8、9、11、27、29 章正文程式碼塊掛本倉 `source=` 錨點
- 配套版本：`v0.1.0-20261210`（registry 凍結 tag，程式碼以此為準）

| 章 | 章題 | 對應原始檔 |
| :--- | :--- | :--- |
| 8 | 座標系與單位對齊 | `check_alignment.py` |
| 9 | glTF 規範與壓縮 | `compress-pipeline/make-baseline.mjs` + `compress-pipeline/compress.mjs` + `compress-pipeline/stats.mjs` |
| 11 | 資產體檢與質檢紅線 | `asset-check/asset_check.py` |
| 27 | 案例三 AI 資產質檢流水線 | `quality-gate/qg/rules.py` + `quality-gate/qg/ai_assist.py` + `quality-gate/qg/pipeline.py` + `quality-gate/qg/report.py` + `quality-gate/selftest.py` |
| 29 | 自動化構建與上線交付 | `build-pipeline/build_pipeline.py` + `build-pipeline/version_registry.py` + `build-pipeline/fallback_gate.py` + `build-pipeline/test/selftest.py` |

