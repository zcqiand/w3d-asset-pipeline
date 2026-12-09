// glTF 压缩流水线：对同一份输入分别产出 baseline / draco / ktx2 / meshopt / combo
// 五种产物，保证量化对比里所有数值同源同件。
//
// 运行：
//   node compress.mjs --scheme draco                       # 单方案（默认输入 output/baseline.glb）
//   node compress.mjs --scheme all                         # 五种产物一次跑全
//   node compress.mjs --input 某模型.glb --scheme ktx2     # 指定任意输入
//
// 方案开关命名与消费端 ?variant= 参数逐字一致：baseline|draco|ktx2|meshopt|combo。
// 第 29 章的流水线编排将复用本工程。
//
// 实现分两条路，对应 gltf-transform 的「脚本库 + CLI」双形态：
// - draco / meshopt / baseline：脚本 API（@gltf-transform/functions），
//   好处是压缩参数都写成代码里的命名常量，读者可以直接改数重跑；
// - ktx2 / combo：转发给 @gltf-transform/cli 的 etc1s 子命令。原因：脚本侧的
//   textureCompress 只支持 png/jpeg/webp/avif 四种目标格式，Basis Universal
//   转码（KHR_texture_basisu）CLI 内部通过调用外部工具 toktx 完成——
//   这是 gltf-transform 上游的固定分工，不是本工程的选择。
//   因此 KTX2 方案要求本机装有 KTX-Software（toktx 在 PATH，或用 --toktx 指定目录）。

import { NodeIO } from '@gltf-transform/core';
import { KHRDracoMeshCompression, EXTMeshoptCompression, KHRMeshQuantization, KHRTextureBasisu } from '@gltf-transform/extensions';
import { dedup, prune, weld, draco, meshopt } from '@gltf-transform/functions';
import draco3d from 'draco3dgltf';
import { MeshoptEncoder } from 'meshoptimizer';
import { spawnSync } from 'node:child_process';
import { existsSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const DEFAULT_INPUT = join(__dirname, 'output', 'baseline.glb');
// 本机暂存 toktx 的候选位置（见 README「KTX2 依赖」）；正式安装则直接走 PATH
const LOCAL_TOKTX_DIR = join(__dirname, 'tools', 'ktx-bin');

// ---------------------------------------------------------------------------
// 参数解析
// ---------------------------------------------------------------------------
function parseArgs(argv) {
  const get = (name, fallback) => {
    const i = argv.indexOf(name);
    return i > -1 ? argv[i + 1] : fallback;
  };
  const input = get('--input', DEFAULT_INPUT);
  const scheme = get('--scheme', 'all');
  const toktxDir = get('--toktx', null);
  const SCHEMES = ['baseline', 'draco', 'ktx2', 'meshopt', 'combo'];
  const wanted = scheme === 'all' ? SCHEMES : scheme.split(',');
  for (const s of wanted) {
    if (!SCHEMES.includes(s)) {
      console.error(`未知方案「${s}」，可选：${SCHEMES.join(' | ')} 或 all`);
      process.exit(1);
    }
  }
  return { input, wanted, toktxDir };
}

// ---------------------------------------------------------------------------
// I/O 实例：注册压缩相关扩展与 wasm 编解码依赖。
// 依赖注册只做一次、全方案共用——draco 编码器与解码器是两个独立 wasm 模块，
// 读取 Draco 产物做后续组合压缩时用解码器，写出处用编码器。
// ---------------------------------------------------------------------------
const io = new NodeIO()
  .registerExtensions([KHRDracoMeshCompression, EXTMeshoptCompression, KHRMeshQuantization, KHRTextureBasisu])
  .registerDependencies({
    'draco3d.encoder': await draco3d.createEncoderModule(),
    'draco3d.decoder': await draco3d.createDecoderModule(),
    // meshopt 的编码发生在写盘阶段（与 draco 的转换阶段不同），encoder 必须挂到 IO 上
    'meshopt.encoder': MeshoptEncoder,
  });

// ---------------------------------------------------------------------------
// 脚本 API 路：通用预优 + 方案级压缩。
// 预优三步对所有方案一致，是量化对比公平性的前提：dedup 合并重复的访问器与贴图、
// prune 清掉场景里未被引用的残留资源、weld 合并重复顶点——输入若带着重复数据
// 进压缩，各方案省下的体积里会混入「本来就该删掉」的份额，矩阵数值就失真了。
// ---------------------------------------------------------------------------
async function compressByScript(inputPath, outPath, applyScheme) {
  const doc = await io.read(inputPath);
  await doc.transform(dedup(), prune(), weld(), ...(applyScheme ? [applyScheme] : []));
  // Windows 盘符会被 NodeIO 误读成 URI 协议，写出一律传相对路径（见 make-baseline.mjs 同注）
  await io.write(outPath, doc);
}

// ---------------------------------------------------------------------------
// CLI 路：KTX2 / 组合。toktx 定位顺序：--toktx 参数 → 仓内 tools/ktx-bin → PATH。
// 找不到就给出明确的安装指引后退出，而不是留下一个静默失败的半成品。
// ---------------------------------------------------------------------------
function resolveToktxEnv(cliToktxDir) {
  const env = { ...process.env };
  const dir = cliToktxDir || (existsSync(join(LOCAL_TOKTX_DIR, 'toktx.exe')) ? LOCAL_TOKTX_DIR : null);
  if (dir) env.PATH = `${dir};${env.PATH || ''}`;
  return env;
}

function compressByCli(inputPath, outPath, toktxDir) {
  const cliJs = join(__dirname, 'node_modules', '@gltf-transform', 'cli', 'bin', 'cli.js');
  if (!existsSync(cliJs)) {
    console.error('未找到 @gltf-transform/cli，请先执行：npm install');
    process.exit(1);
  }
  const probe = spawnSync(process.execPath, [cliJs, '--version'], { encoding: 'utf8' });
  const r = spawnSync(
    process.execPath,
    [cliJs, 'etc1s', inputPath, outPath],
    { encoding: 'utf8', env: resolveToktxEnv(toktxDir) },
  );
  if (r.status !== 0) {
    const hint = /toktx/i.test(r.stderr || '')
      ? '（toktx 未找到或执行失败：请安装 KTX-Software 并让 toktx 在 PATH，或用 --toktx 指定其所在目录）'
      : '';
    console.error(`etc1s 转码失败 ${hint}\n${r.stderr || r.stdout}`);
    process.exit(1);
  }
}

// ---------------------------------------------------------------------------
// 主流程
// ---------------------------------------------------------------------------
const { input, wanted, toktxDir } = parseArgs(process.argv.slice(2));
if (!existsSync(input)) {
  console.error(`输入不存在：${input}（先用 node make-baseline.mjs 生成基准件）`);
  process.exit(1);
}
await MeshoptEncoder.ready; // meshoptimizer 的 wasm 初始化是异步的，必须先等就绪

const stem = input.replace(/\.[^.]+$/, '');
for (const scheme of wanted) {
  const t0 = performance.now();
  let outPath;
  if (scheme === 'baseline') {
    // baseline 产物也走一遍完整读写：证明基准件本身不依赖任何压缩扩展，
    // 与四条压缩产物之间唯一的变量就是压缩本身
    outPath = `${stem}-baseline.glb`;
    await compressByScript(input, outPath, null);
  } else if (scheme === 'draco') {
    outPath = `${stem}-draco.glb`;
    await compressByScript(input, outPath, draco({
      method: 'edgebreaker', // 边破断法：压缩率优于顺序编码，通用默认选择
      encodeSpeed: 5,
      decodeSpeed: 5,        // 5/5 = 压缩率与编解码速度的中位档，先取中性档位做对照
    }));
  } else if (scheme === 'meshopt') {
    outPath = `${stem}-meshopt.glb`;
    await compressByScript(input, outPath, meshopt({
      encoder: MeshoptEncoder,
      level: 'medium',       // medium = 压缩率与编码耗时折中；high 只在离线批处理里值得
    }));
  } else if (scheme === 'ktx2') {
    outPath = `${stem}-ktx2.glb`;
    compressByCli(input, outPath, toktxDir);
  } else if (scheme === 'combo') {
    // 组合 = Draco（压几何）+ KTX2（压贴图），两级作用对象不相交，收益天然可叠加。
    // 顺序必须先 KTX2 后 Draco：CLI 读入 Draco 文件时会把几何解码还原，
    // 后做的 Draco 若先做就会被转码这一步冲掉
    const midPath = `${stem}-combo-mid.glb`;
    compressByCli(input, midPath, toktxDir);
    outPath = `${stem}-combo.glb`;
    await compressByScript(midPath, outPath, draco({ method: 'edgebreaker', encodeSpeed: 5, decodeSpeed: 5 }));
    if (existsSync(midPath)) {
      const { unlinkSync } = await import('node:fs');
      unlinkSync(midPath);
    }
  }
  const bytes = statSync(outPath).size;
  const sec = ((performance.now() - t0) / 1000).toFixed(1);
  console.log(`[${scheme}] ${outPath}  ${bytes} 字节（${(bytes / 1048576).toFixed(2)} MB，耗时 ${sec}s）`);
}
console.log('');
console.log('五态产物齐备后运行：node stats.mjs > stats.md');
