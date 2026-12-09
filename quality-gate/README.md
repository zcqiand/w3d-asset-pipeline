# quality-gate：资产质检流水线（配置化封装层）

对单件/成批 glb 资产执行质检红线核验，产出统一结构报告（json + markdown 双件）。

## 与 `../asset-check/asset_check.py` 的关系

本目录是 `asset_check.py` 的**系统化封装**：判定口径、阈值取值、四类检查项
（面数 / 命名 / 贴图尺寸 / 材质完整性）完全沿用权威件，**不改口径、不改阈值**。
全部数值经 `import asset_check` 从 `asset_check.THRESHOLDS` 读取，本目录任何
文件不得复制数值；阈值取值依据 `source: ch11 红线体系`。

封装带来的增量只有三件事：

1. **检查项配置化**：`config/checks.json` 声明启用哪些检查项及参数引用键，
   新增/停用检查项不动引擎代码；
2. **报告契约化**：`qg/report.py` 产出统一 schema（文件/项/判定/读数/建议），
   json 与 markdown 同源双件，下游消费方以此 schema 为对接契约，不得另立格式；
3. **流水线扩展位**：`qg/pipeline.py` 的 AI 引擎 `run_ai_checks(doc, bin_chunk,
   glb_dir, cfg)` 由 `qg/ai_assist.py` 提供实现，`ai_engine.enabled` 开关控制，
   缺省关闭。

## AI 引擎（qg/ai_assist.py）

与规则引擎并行的第二检测引擎，机制为**启发式几何分析**，不使用神经网络
模型——「AI 辅助检测」词面指其在流水线中的角色，机制以 `qg/ai_assist.py`
实现为准。纯 stdlib 零新依赖，禁网络/LLM API 调用，CI 无头可跑。

谱面四项（项名逐字沿 ch15 表 15-2，禁增删改）：

| 谱面项 | 检测机制 | 与规则引擎的分立 |
| --- | --- | --- |
| 破面 | 退化三角形 census（零面积/面内重复顶点索引，索引面表直算） | 规则引擎不查几何退化 |
| 非流形 | 边使用计数：一条边被 >2 面共用的边数 census | 同上 |
| 面数超标 | 面数落警告线—阻断线预警带出「疑似」（数值仍取 THRESHOLDS） | 规则判级，本引擎只提示复核不判 FAIL |
| 贴图缺失 | image 引用悬挂（二进制段越界/data URI 解不开/外链缺失零字节） | 规则判完整性，本引擎判引用悬挂 |

判定制式（R2）：全部输出 verdict 恒为 `SUSPECT`，不产生 FAIL/WARN 判定词，
不影响文件级判定与退出码；报告 schema 不变（file/item/verdict/reading/
suggest）。每项读数内嵌 confidence（0-1 启发式评分，公式写死在
`ai_assist.py` 各检测器 docstring）。suggest 接精修工序映射表
`AI_REFINEMENT_MAPPING`：谱面四项 → ch16 精修线真实工序（工序名照录
`web3d-engineering-book/lab/ch16/ai-refinery/`：诊断 diagnose.py / 几何清理
clean_high.py / 体素重拓扑 voxel_topo.py / 法线/AO 烘焙 bake.py）。

## 目录结构

```
quality-gate/
├── config/checks.json   # 检查项配置（含阈值引用键，零数值）
├── qg/
│   ├── rules.py         # 规则引擎：加载配置→逐项执行→PASS/WARN/FAIL
│   ├── ai_assist.py     # AI 辅助引擎：启发式几何分析四检测器，输出恒 SUSPECT
│   ├── report.py        # 统一报告结构 + json/markdown 双件输出
│   └── pipeline.py      # 流水线：资产列表→规则引擎→AI 引擎→报告
├── selftest.py          # 自测（最小 GLB 构造，退出码 0=过 / 2=不过）
└── records/             # 自测回执
```

## 用法

```bash
python -X utf8 selftest.py                 # 自测
python -X utf8 -m qg.pipeline <glb或目录> --out <报告基名>   # 在本目录下运行
```

流水线退出码沿用 asset_check 约定：0=全部通过；1=仅警告级；2=任一阻断级。
