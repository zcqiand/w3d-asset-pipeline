# compress-pipeline - glTF 压缩流水线（ch09）

对任意一份 glb 输入，产出 baseline / draco / ktx2 / meshopt / combo 五种产物，
并给出量化统计表。第 9 章的全部量化对比数值同源于同一组产物；
第 29 章的流水线编排将复用本工程。

## 基准件

`make-baseline.mjs` 程序化生成约 50MB 的基准件（900×900 地形网格、811,801 顶点、
1,620,000 三角形、内嵌 2048×2048 PNG）。生成过程完全确定性（固定种子噪声），
删除后重跑逐字节还原，全章量化数值因此可复现。

默认参数实测（2026-12-07）：

| 项目 | 实测值 |
| :--- | :--- |
| 文件字节 | 55,228,960（52.67 MB） |
| 顶点 / 三角形 | 811,801 / 1,620,000 |
| 贴图 | 2048×2048 PNG，9.36 MB |
| 生成耗时 | 约 1.3 s |

```bash
node make-baseline.mjs            # 产物：output/baseline.glb
```

## 压缩

```bash
node compress.mjs --scheme all        # 五种产物一次跑全
node compress.mjs --scheme draco      # 单方案：baseline | draco | ktx2 | meshopt | combo
node compress.mjs --input 任意.glb --scheme ktx2
```

四方案与 gltf-transform CLI 的等价命令（脚本工程内已按等价流程实现，此处供单独使用）：

```bash
npx gltf-transform draco  输入.glb 输出.glb                 # Draco 几何压缩
npx gltf-transform meshopt 输入.glb 输出.glb                # meshopt 几何+缓冲压缩
npx gltf-transform etc1s  输入.glb 输出.glb                 # KTX2（ETC1S 档，经 Basis Universal 转码）
# 组合：先 KTX2 后 Draco（CLI 读入 Draco 文件会把几何解码还原，顺序反了会冲掉几何压缩）
npx gltf-transform etc1s 输入.glb 中间.glb && npx gltf-transform draco 中间.glb 输出.glb
```

### KTX2 依赖

KTX2 方案依赖外部转码工具 **KTX-Software 4.4+**（@gltf-transform/cli 的 etc1s
子命令在内部调用其 `ktx` 工具；脚本侧 textureCompress 本身只支持
png/jpeg/webp/avif，不含 KTX2）。安装方式二选一：

1. 安装 [KTX-Software](https://github.com/KhronosGroup/KTX-Software/releases) 后保证 `ktx` 在 PATH；
2. 或把工具目录放到 `tools/ktx-bin/`（本目录不入库，compress.mjs 自动探测），
   也可用 `--toktx <目录>` 显式指定。

Draco / meshopt / baseline 无此依赖（wasm 编解码器随 npm 依赖自带）。

## 统计

```bash
node stats.mjs > stats.md          # markdown 表打到 stdout，可重定向
```

当前五态实测（2026-12-07，基准件同源；画质对照截图与加载耗时由主仓
`lab/ch09/compress-lab` 同机位实测，不在本表）：

| 产物 | 文件体积 | 相对基准 | 顶点数 | 三角形数 | 贴图 | 携带扩展 |
| :--- | ---: | ---: | ---: | ---: | --- | --- |
| baseline | 52.67 MB | 100.0% | 811,801 | 1,620,000 | 9.36MB png | 无 |
| draco | 12.78 MB | 24.3% | 811,801 | 1,620,000 | 9.36MB png | KHR_draco_mesh_compression |
| ktx2 | 43.86 MB | 83.3% | 811,801 | 1,620,000 | 0.54MB ktx2 | KHR_texture_basisu |
| meshopt | 18.79 MB | 35.7% | 811,801 | 1,620,000 | 9.36MB png | EXT_meshopt_compression、KHR_mesh_quantization |
| combo | 3.97 MB | 7.5% | 811,801 | 1,620,000 | 0.54MB ktx2 | KHR_draco_mesh_compression、KHR_texture_basisu |

## 取舍矩阵（数据面）

矩阵正式表在第 9 章正文；下表为数据面留空位，定性结论由正文按实测结果回填。

| 方案 | 体积（MB，基准件实测） | 画质 | 解码成本 | 兼容面 |
| :--- | ---: | :--- | :--- | :--- |
| Draco | 12.78 | 待实测回填 | 待实测回填 | 待实测回填 |
| KTX2 | 43.86 | 待实测回填 | 待实测回填 | 待实测回填 |
| meshopt | 18.79 | 待实测回填 | 待实测回填 | 待实测回填 |
| Draco+KTX2 | 3.97 | 待实测回填 | 待实测回填 | 待实测回填 |

## 依赖版本

`@gltf-transform/core` / `functions` / `extensions` / `cli` 均锁 4.5.1
（以仓库根 version-lock.json 为准）；编码依赖 draco3dgltf@1.5.9、
meshoptimizer@1.3.0（npm 实测锁定，禁止 ^ ~ 浮动）。

## 目录

```
make-baseline.mjs   基准件生成（确定性，约 50MB）
compress.mjs        压缩流水线（五态产物）
stats.mjs           量化统计表（markdown 输出）
tools/ktx-bin/      KTX-Software 工具本机暂存位（不入库）
output/             产物目录（不入库，全部可再生成）
```
