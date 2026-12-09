# w3d-asset-pipeline — Web 3D 资产管线工具仓

《Web 3D 资产工程》绑定案例仓：资产对齐检查、压缩流水线、红线体检、双引擎质检台、
构建流水线五件套，均可独立运行、可接团队 CI。本仓为独立案例仓（xr-code-suite 治理，
冻结 tag 交付），与书籍章节的绑定关系见各组件标注的章号。

## 组件总览

| 组件 | 章 | 职能 | 退出码约定 |
| :--- | :--- | :--- | :--- |
| `check_alignment.py` | ch08 | 轴向/单位/Pivot 三项对齐核对 | 0=全对上（或未用 `--check`）；1=任一项对不上 |
| `compress-pipeline/` | ch09 | 基准件生成 + 四种压缩 + 量化统计 | 常规构建脚本，失败即非零 |
| `asset-check/` | ch11 | 质检红线逐项核验（面数/命名/贴图尺寸/材质完整性） | 0=全部通过；1=仅警告级；2=任一阻断级 |
| `quality-gate/` | ch27 | 双引擎质检台：规则引擎 + AI 辅助检查 | 0=全过；1=仅警告级；2=任一阻断级 |
| `build-pipeline/` | ch29 | 四段编排：提交收集→质检→压缩→校验集成 | 0=四段全过；1=仅警告级；2=任一阻断 |

## check_alignment.py — 对齐检查脚本（ch08）

读一份 `.glb`，对轴向、单位、Pivot 三项逐一核对并给出结论（与第 8 章对照表同源口径）。零第三方依赖：只解析 GLB 容器的 JSON 段，取 POSITION 存取器的 min/max 声明推包围盒，不读二进制段。

```bash
python check_alignment.py <文件.glb>                     # 打印逐项核对报告
python check_alignment.py <文件.glb> --check             # 严格模式：任一项对不上退出码 1
python check_alignment.py <文件.glb> --expect-height 2.45  # 指定建模基准总高（米），默认 2.45
```

退出码约定：`0` = 三项全对上（或未用 `--check`）；`1` = 任一项对不上。

## compress-pipeline — glTF 压缩流水线（ch09）

基准件生成、Draco/KTX2/meshopt/组合四种压缩与量化统计，约 200 行量级的独立可复用脚本集。命令对照、KTX2 依赖说明与取舍矩阵数据面见 `compress-pipeline/README.md`。

## asset-check — 自动检查脚本（ch11）

对 glb 资产逐项核验质检红线四维（面数/命名/贴图尺寸/材质完整性），输出逐项
判定 + 汇总的检查报告（可读文本 + `--report` 结构化 JSON）。阈值集中在脚本
顶部配置段，可用命令行参数临时覆盖。零第三方依赖：只解析 GLB 容器的 JSON 段
与贴图头字段（PNG/JPEG），面数取存取器声明计数，不展开几何二进制。

```bash
python asset-check/asset_check.py <文件.glb | 目录>        # 逐项判定 + 汇总
python asset-check/asset_check.py <目录> --report 报告.json # 另存结构化检查报告
python asset-check/asset_check.py <目录> --tri-warn 30000 --tri-block 50000 --tex-side 2048
```

退出码约定（CI 接入形态的接口位）：`0` = 全部通过（合格）；`1` = 仅触发警告级
（可入库须整改）；`2` = 任一触发阻断级（不可入库）。接 CI 只看退出码即可判级。

> 红线取值说明：面数两线（警告/阻断）、贴图单边上限的当前取值随第 11 章
> checklist 落定；团队口径变化时只改脚本顶部阈值配置段一处。

## quality-gate — 双引擎质检台（ch27）

规则引擎（`checks.json` 配置面驱动）与 AI 辅助检查双引擎，产可读报告 + 结构化
JSON 回执。组件结构、检查项配置与扩展方式见 `quality-gate/README.md`。

## build-pipeline — 资产构建流水线（ch29）

四段编排（提交收集→质检→压缩→校验集成），组件零改写接线：质检段调 `asset-check`
与 `quality-gate`，压缩段调 `compress-pipeline`，各走一条命令、各回一个退出码。
自测与演练记录见 `build-pipeline/records/`，组件说明见 `build-pipeline/README.md`。
