// 压缩前后量化统计：对 output/ 下的五态产物各读一遍，输出一张 markdown 表。
// 表里所有数值都从文件本体解析（体积、顶点数、三角形数、贴图格式与尺寸、携带的
// 扩展），不依赖任何手抄数字——量化对比表的可信度建立在这个同源纪律上。
//
// 运行：node stats.mjs                        # 表格直接打到 stdout，可重定向
//       node stats.mjs > ../../_work/ch009-stats.md
// 参数：--dir <目录>（默认 output/）  --prefix <文件名前缀>（默认 baseline）

import { NodeIO } from '@gltf-transform/core';
import { KHRDracoMeshCompression, EXTMeshoptCompression, KHRMeshQuantization, KHRTextureBasisu } from '@gltf-transform/extensions';
import draco3d from 'draco3dgltf';
import { MeshoptDecoder } from 'meshoptimizer';
import { readdirSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));

function parseArgs(argv) {
  const get = (name, fallback) => {
    const i = argv.indexOf(name);
    return i > -1 ? argv[i + 1] : fallback;
  };
  return {
    dir: get('--dir', join(__dirname, 'output')),
    prefix: get('--prefix', 'baseline'),
  };
}

// 读 draco 产物需要解码器 wasm（读取时几何会被还原到内存），贴图扩展照常注册
const io = new NodeIO()
  .registerExtensions([KHRDracoMeshCompression, EXTMeshoptCompression, KHRMeshQuantization, KHRTextureBasisu])
  .registerDependencies({
    'draco3d.encoder': await draco3d.createEncoderModule(),
    'draco3d.decoder': await draco3d.createDecoderModule(),
    'meshopt.decoder': MeshoptDecoder, // 读 meshopt 产物在预读阶段就要解码器
  });

// 图片像素尺寸直接从文件头读：PNG 的宽高在 IHDR 块（固定偏移 16/20），
// KTX2 的宽高在容器头（固定偏移 20/24），都比引入图片解码库轻得多
function imageInfo(rawImage, mimeType) {
  // getImage() 返回 Uint8Array，读整数偏移前包一层 Buffer 借用其视图（不复制数据）
  const image = Buffer.from(rawImage.buffer, rawImage.byteOffset, rawImage.byteLength);
  if (mimeType === 'image/png' && image.length > 24) {
    return `${image.readUInt32BE(16)}×${image.readUInt32BE(20)}`;
  }
  if (mimeType === 'image/ktx2' && image.length > 28) {
    return `${image.readUInt32LE(20)}×${image.readUInt32LE(24)}`;
  }
  return '未知';
}

const { dir, prefix } = parseArgs(process.argv.slice(2));
// baseline 行直接取原始基准件（prefix.glb）：它是全章量化的唯一同源件，
// 比流水线重写一遍的副本更严格；其余四态按方案固定序排，与正文矩阵行序一致
const ORDER = ['baseline', 'draco', 'ktx2', 'meshopt', 'combo'];
const files = readdirSync(dir)
  .filter((f) => f.startsWith(prefix) && f.endsWith('.glb') && f !== `${prefix}-baseline.glb`)
  .sort((a, b) => {
    const rank = (f) => ORDER.indexOf(f.replace(/\.glb$/, '').replace(`${prefix}-`, ''));
    return rank(a) - rank(b);
  });
if (files.length === 0) {
  console.error(`在 ${dir} 没找到 ${prefix}*.glb（先跑 node compress.mjs --scheme all）`);
  process.exit(1);
}

const baseBytes = statSync(join(dir, files[0])).size;
console.log(`# ch09 压缩量化统计（基准件：${files[0]}，同源同件）\n`);
console.log('| 产物 | 文件体积 | 相对基准 | 顶点数 | 三角形数 | 贴图 | 贴图尺寸 | 携带扩展 |');
console.log('| :--- | ---: | ---: | ---: | ---: | --- | --- | --- |');

for (const file of files) {
  const path = join(dir, file);
  const bytes = statSync(path).size;
  const doc = await io.read(path);
  const root = doc.getRoot();

  let vertices = 0;
  let triangles = 0;
  for (const mesh of root.listMeshes()) {
    for (const prim of mesh.listPrimitives()) {
      const position = prim.getAttribute('POSITION');
      vertices += position ? position.getCount() : 0;
      const indices = prim.getIndices();
      const count = indices ? indices.getCount() : position ? position.getCount() : 0;
      triangles += Math.floor(count / 3);
    }
  }
  const textures = root.listTextures().map((t) => {
    const img = t.getImage();
    return `${(img.byteLength / 1048576).toFixed(2)}MB ${t.getMimeType().replace('image/', '')}`;
  });
  const dims = root.listTextures().map((t) => imageInfo(t.getImage(), t.getMimeType()));

  // 变体名从文件名取：baseline-<变体>.glb，基准件本身记为 baseline
  const variant = file === `${prefix}.glb` ? 'baseline' : file.replace(/\.glb$/, '').replace(`${prefix}-`, '');
  console.log(
    `| ${variant} | ${(bytes / 1048576).toFixed(2)} MB（${bytes} 字节）` +
      ` | ${(bytes / baseBytes * 100).toFixed(1)}%` +
      ` | ${vertices.toLocaleString()} | ${triangles.toLocaleString()}` +
      ` | ${textures.join(' + ') || '无'} | ${dims.join(' + ') || '—'}` +
      ` | ${root.listExtensionsUsed().map((e) => e.extensionName).join('、') || '无'} |`,
  );
}
console.log('');
console.log('> 画质与加载耗时两列不在本脚本面内：画质对照由消费端同机位截图（compress-lab）观察，');
console.log('> 加载耗时在 compress-lab 面板实测打点，两端数据同源于同一组产物。');
