// 程序化生成约 50MB 的基准件 glb：一片带起伏的地形网格 + 内嵌 2048×2048 贴图。
// 全章的体积、画质、加载对比都以这一份文件为同源基准——因此生成过程刻意做成
// 完全确定性的：噪声用固定种子，重跑产物逐字节一致，删掉后重新生成都不会引入偏差。
//
// 运行：node make-baseline.mjs            （产物写到 output/baseline.glb）
//       node make-baseline.mjs --grid 900 --texture 2048   （默认值即这两个）
//
// 体积构成声明（默认参数实测）：几何约 45MB（位置+法线+UV 各 4 字节浮点分量，
// 索引因顶点数超过 65535 必须用 32 位），贴图 PNG 约 5MB，实测总数以脚本输出为准。

import { Document, NodeIO } from '@gltf-transform/core';
import { deflateSync } from 'node:zlib';
import { mkdirSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const OUT_PATH = join(__dirname, 'output', 'baseline.glb');

// 解析两个可选参数：网格密度决定几何体积，贴图边长决定图片体积
const args = process.argv.slice(2);
const gridArg = args.indexOf('--grid');
const texArg = args.indexOf('--texture');
const GRID = gridArg > -1 ? Number(args[gridArg + 1]) : 900;
const TEX_SIZE = texArg > -1 ? Number(args[texArg + 1]) : 2048;
const TERRAIN_SIZE = 10; // 地形边长（米），与全书米制口径一致

// ---------------------------------------------------------------------------
// 确定性噪声：LCG 整数哈希 + 双线性插值，不依赖任何外部库。
// 之所以不用 Math.random，是因为基准件要求「重跑逐字节一致」——
// 同一份数值口径的量化对比表，前提是基准件本身可复现。
// ---------------------------------------------------------------------------
function hash2(ix, iz, seed) {
  let h = (ix * 374761393 + iz * 668265263 + seed * 1274126177) >>> 0;
  h = (h ^ (h >>> 13)) >>> 0;
  h = Math.imul(h, 1274126177) >>> 0;
  return ((h ^ (h >>> 16)) >>> 0) / 4294967295;
}

function valueNoise(x, z, seed) {
  const ix = Math.floor(x), iz = Math.floor(z);
  const fx = x - ix, fz = z - iz;
  // 平滑插值（smoothstep）让相邻格之间过渡不生硬，否则地形会呈现明显菱形折痕
  const sx = fx * fx * (3 - 2 * fx);
  const sz = fz * fz * (3 - 2 * fz);
  const a = hash2(ix, iz, seed), b = hash2(ix + 1, iz, seed);
  const c = hash2(ix, iz + 1, seed), d = hash2(ix + 1, iz + 1, seed);
  return a + (b - a) * sx + (c - a) * sz + (a - b - c + d) * sx * sz;
}

// 四个倍频叠加（fbm）：单层噪声太「圆」，叠加后才有真实地形的大起伏叠小细节
function heightAt(u, v) {
  const x = u * 48, z = v * 48;
  let h = 0, amp = 1, freq = 1, norm = 0;
  for (let o = 0; o < 4; o++) {
    h += valueNoise(x * freq, z * freq, 7 + o * 131) * amp;
    norm += amp;
    amp *= 0.5;
    freq *= 2.1;
  }
  return (h / norm - 0.5) * 1.6; // 振幅约 ±0.8 米，地形感足够又不夸张
}

// ---------------------------------------------------------------------------
// 几何：GRID×GRID 网格，顶点带位置/法线/UV 三组属性。
// 法线直接由已算好的高度场做中心差分得到——省掉一遍几何法线的另算成本，
// 对连续高度场来说两种算法结果肉眼无差。
// ---------------------------------------------------------------------------
console.log(`生成几何：${GRID}×${GRID} 网格…`);
const VERTS = GRID + 1;
const positions = new Float32Array(VERTS * VERTS * 3);
const normals = new Float32Array(VERTS * VERTS * 3);
const uvs = new Float32Array(VERTS * VERTS * 2);
const heights = new Float32Array(VERTS * VERTS);

for (let j = 0; j < VERTS; j++) {
  for (let i = 0; i < VERTS; i++) {
    const u = i / GRID, v = j / GRID;
    const k = j * VERTS + i;
    heights[k] = heightAt(u, v);
    positions[k * 3] = u * TERRAIN_SIZE;
    positions[k * 3 + 1] = heights[k];
    positions[k * 3 + 2] = v * TERRAIN_SIZE;
    uvs[k * 2] = u;
    uvs[k * 2 + 1] = v;
  }
}
for (let j = 0; j < VERTS; j++) {
  for (let i = 0; i < VERTS; i++) {
    const k = j * VERTS + i;
    // 中心差分取高度场梯度：法线 = normalize(-dh/dx, 1, -dh/dz)
    const hl = heights[j * VERTS + Math.max(i - 1, 0)];
    const hr = heights[j * VERTS + Math.min(i + 1, GRID)];
    const hd = heights[Math.max(j - 1, 0) * VERTS + i];
    const hu = heights[Math.min(j + 1, GRID) * VERTS + i];
    const step = (2 * TERRAIN_SIZE) / GRID;
    const dx = (hr - hl) / (2 * step);
    const dz = (hu - hd) / (2 * step);
    const len = Math.hypot(dx, 1, dz);
    normals[k * 3] = -dx / len;
    normals[k * 3 + 1] = 1 / len;
    normals[k * 3 + 2] = -dz / len;
  }
}
// 索引：顶点数远超 65535，Uint16 装不下，必须 Uint32
const indices = new Uint32Array(GRID * GRID * 6);
let ii = 0;
for (let j = 0; j < GRID; j++) {
  for (let i = 0; i < GRID; i++) {
    const a = j * VERTS + i, b = a + 1, c = a + VERTS, d = c + 1;
    indices[ii++] = a; indices[ii++] = c; indices[ii++] = b;
    indices[ii++] = b; indices[ii++] = c; indices[ii++] = d;
  }
}
console.log(`几何完成：${VERTS * VERTS} 顶点 / ${GRID * GRID * 2} 三角形`);

// ---------------------------------------------------------------------------
// 贴图：程序化生成 2048² RGB 像素再压成 PNG。
// 颜色按高度分带（低处草地、高处岩面）叠加细颗粒噪声——细颗粒是有意为之：
// 高频噪声几乎压不动 PNG，基准件的图片体积才稳定可复现。
// ---------------------------------------------------------------------------
console.log(`生成贴图：${TEX_SIZE}×${TEX_SIZE} PNG…`);
const px = Buffer.alloc(TEX_SIZE * TEX_SIZE * 3);
for (let y = 0; y < TEX_SIZE; y++) {
  for (let x = 0; x < TEX_SIZE; x++) {
    const u = x / TEX_SIZE, v = y / TEX_SIZE;
    const h = heightAt(u, v) / 1.6 + 0.5; // 还原到 0-1 便于分带
    const grain = valueNoise(x * 2.7, y * 2.7, 999) * 0.22; // 细颗粒：抬住 PNG 体积
    const veg = Math.max(0, Math.min(1, 1.4 - h * 2)); // 低处草地权重
    let r = 0.45 + veg * 0.08 - h * 0.22 + grain - 0.1;
    let g = 0.52 + veg * 0.14 - h * 0.08 + grain - 0.1;
    let b = 0.38 + veg * 0.02 - h * 0.05 + grain - 0.1;
    const k = (y * TEX_SIZE + x) * 3;
    px[k] = Math.max(0, Math.min(255, Math.round(r * 255)));
    px[k + 1] = Math.max(0, Math.min(255, Math.round(g * 255)));
    px[k + 2] = Math.max(0, Math.min(255, Math.round(b * 255)));
  }
}
// 手写 PNG：格式固定（8 字节签名 + IHDR + IDAT + IEND），行滤波取 0（None）。
// 值得手写的原因：只为基准件引入 sharp 一类的图片库不划算，核心库 zlib 已够用。
function crc32(buf) {
  let c, table = crc32.table;
  if (!table) {
    table = crc32.table = new Int32Array(256);
    for (let n = 0; n < 256; n++) {
      c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c;
    }
  }
  let crc = -1;
  for (let i = 0; i < buf.length; i++) crc = (crc >>> 8) ^ table[(crc ^ buf[i]) & 0xff];
  return (crc ^ -1) >>> 0;
}
function pngChunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([len, body, crc]);
}
const ihdr = Buffer.alloc(13);
ihdr.writeUInt32BE(TEX_SIZE, 0);
ihdr.writeUInt32BE(TEX_SIZE, 4);
ihdr[8] = 8;  // 位深
ihdr[9] = 2;  // 颜色类型 2 = RGB
// 每行前置一个滤波字节（0 = None）：细颗粒噪声下 None 与其他滤波压缩率几乎持平，
// 取最简单的一种保证行为可预期
const raw = Buffer.alloc(TEX_SIZE * (TEX_SIZE * 3 + 1));
for (let y = 0; y < TEX_SIZE; y++) {
  raw[y * (TEX_SIZE * 3 + 1)] = 0;
  px.copy(raw, y * (TEX_SIZE * 3 + 1) + 1, y * TEX_SIZE * 3, (y + 1) * TEX_SIZE * 3);
}
const png = Buffer.concat([
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
  pngChunk('IHDR', ihdr),
  pngChunk('IDAT', deflateSync(raw, { level: 9 })),
  pngChunk('IEND', Buffer.alloc(0)),
]);
console.log(`贴图完成：PNG ${(png.length / 1048576).toFixed(2)} MB`);

// ---------------------------------------------------------------------------
// 组装 glTF 文档并写 GLB
// ---------------------------------------------------------------------------
const doc = new Document();
const buffer = doc.createBuffer();
const posAcc = doc.createAccessor('positions').setType('VEC3').setArray(positions).setBuffer(buffer);
const nrmAcc = doc.createAccessor('normals').setType('VEC3').setArray(normals).setBuffer(buffer);
const uvAcc = doc.createAccessor('texcoords').setType('VEC2').setArray(uvs).setBuffer(buffer);
const idxAcc = doc.createAccessor('indices').setType('SCALAR').setArray(indices).setBuffer(buffer);

const prim = doc.createPrimitive();
prim.setAttribute('POSITION', posAcc);
prim.setAttribute('NORMAL', nrmAcc);
prim.setAttribute('TEXCOORD_0', uvAcc);
prim.setIndices(idxAcc);

const material = doc.createMaterial('terrain');
// 材质参数沿用第 5 章的金属度/粗糙度口径：地形属于非金属，粗糙度取中高值
material.setBaseColorFactor([1, 1, 1, 1]);
material.setMetallicFactor(0.0);
material.setRoughnessFactor(0.85);
const texture = doc
  .createTexture('terrain-albedo')
  .setImage(png)
  .setMimeType('image/png');
material.setBaseColorTexture(texture);
// 材质必须显式挂到 Primitive 上：只创建不挂载的话，材质与贴图
// 不会进入导出文件，压缩预优的 prune 会把它当孤儿资源清掉
prim.setMaterial(material);

const mesh = doc.createMesh('terrain-mesh').addPrimitive(prim);
const node = doc.createNode('terrain').setMesh(mesh);
const scene = doc.createScene('baseline-scene').addChild(node);
doc.getRoot().setDefaultScene(scene); // GLB 必须声明默认场景，否则读者端加载器会报场景缺失

mkdirSync(dirname(OUT_PATH), { recursive: true });
const io = new NodeIO();
// Windows 绝对路径里的盘符「D:」会被 NodeIO 误读成 URI 协议，
// 写文件必须传相对路径（相对 cwd），统计字节再用绝对路径
await io.write(join('output', 'baseline.glb'), doc);

const bytes = statSync(OUT_PATH).size;
console.log('');
console.log(`基准件已写出：${OUT_PATH}`);
console.log(`实测字节数：${bytes}（${(bytes / 1048576).toFixed(2)} MB）`);
console.log(
  `几何字节构成：位置 ${(positions.byteLength / 1048576).toFixed(2)} MB + ` +
    `法线 ${(normals.byteLength / 1048576).toFixed(2)} MB + ` +
    `UV ${(uvs.byteLength / 1048576).toFixed(2)} MB + ` +
    `索引 ${(indices.byteLength / 1048576).toFixed(2)} MB`,
);
console.log(`顶点数 ${VERTS * VERTS}，三角形数 ${GRID * GRID * 2}，贴图 ${TEX_SIZE}×${TEX_SIZE} PNG`);
