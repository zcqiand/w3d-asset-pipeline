# build-pipeline — 资产构建流水线（ch29）

四段编排的上线前自动化流程：**提交收集 → 质检 → 压缩 → 校验集成**。
本工程只做编排接线，三个被复用组件零改写（含注释），复用凭据 =
命令行 / 参数面指向原工程。

## 复用面零改写声明

| 复用组件 | 章 | 接入方式 | 改写面 |
| --- | --- | --- | --- |
| `asset-check/` | ch11 | 命令行入口（一条命令、一个退出码，ch11 预留接口位），接三档退出码 | 零改写 |
| `quality-gate/` | ch27 | `-m qg.pipeline` 命令行，只传检查项配置（`config/checks.json`）与报告基名，判级退出码交门禁判阻断 | 零改写 |
| `compress-pipeline/` | ch09 | `node compress.mjs --input <资产> --scheme <方案>`，全走既有参数面，选型回指第 9 章压缩取舍矩阵 | 零改写 |

回退开关双轨校验（`fallback_gate.py`）为接线件：词面同形 + 口径同源回指
ch22 模板 `web3d-engineering-book/lab/ch22/webgpu-dual/`
（fallback-switch.ts / gpu-detect.ts / dual-track.ts，IOU-4 第三处），
模板本体零改写零复制。

## 一条命令运行口径（持续集成接入形态）

零平台绑定，不依赖任何持续集成平台配置文件，看退出码即可判级：

```bash
python -X utf8 build_pipeline.py <资产.glb 或目录> --version v1
python -X utf8 build_pipeline.py <目录> --version v2 --schemes baseline,draco \
    --dist <前端构建产物目录> --registry records/version-registry.json
python -X utf8 test/selftest.py    # 自测
```

退出码约定（沿用 asset-check 既有三档，ch11 接口位，零另立口径）：
`0` = 四段全过；`1` = 仅警告级（可入库须整改）；`2` = 任一阻断级
（质检不过 / 压缩失败 / 双轨校验不过）。阻断即停只覆盖提交收集与质检
两段；压缩与校验集成段的失败按告警级落回执（退出码仍判 2），不停后续段。

## 目录结构

```
build-pipeline/
├── build_pipeline.py      # 编排主链：四段流水线 + 统一退出码表达
├── version_registry.py    # 版本回归校验：变更前后指纹核对 + 版本号登记
│                          # （判定口径回指第 11 章表 11-1，零复述判据数值）
├── fallback_gate.py       # 回退开关双轨校验接线（词面同形回指 ch22 模板）
├── test/selftest.py       # 自测：分段编排断言 + 拦截路径断言（exit 0=全过）
├── records/               # 自测回执与版本登记留档
└── output/runs/           # 每轮回执（pipeline-receipt / artifact-manifest / 双报告）
```

## 四段职责

1. **提交收集**：资产路径 + 版本号入队；路径不存在即门前拦截；
2. **质检段**：asset-check 三档退出码 + quality-gate 判级退出码，
   任一回 2 即门禁阻断，压缩段不再执行；
3. **压缩段**：compress-pipeline 参数化接入，产物落输入资产旁
   （`<去扩展名>-<方案>.glb`，组件既有行为）；
4. **校验集成段**：版本回归核对与登记 + 回退开关双轨校验 +
   产物清单（`artifact-manifest.json`）落盘。
