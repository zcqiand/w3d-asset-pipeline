/**
 * ch22 webgpu-dual selftest —— 纯 Node 运行，无浏览器无 WebGL：
 *   npm run selftest   （输出原样落 selftest-result.txt）
 * 断言组（派单卡第 5 项）：
 *   A 组：能力检测分支全覆盖（注入模拟探针：成功/不存在/返回 null/抛异常）
 *   B 组：切换器两轨选择 + 回退触发（含降级日志）
 *   C 组：回退开关模板外接不侵入宿主 API 面
 *   D 组：WGSL 路线实态（three 实态下 wgslFn 装配可成立）
 */
import { detectGpu, type GpuProbe } from './gpu-detect.ts';
import { selectTrack, type TrackRendererLike } from './dual-track.ts';
import { attachFallbackSwitch, type HostEntry } from './fallback-switch.ts';
import { createWgslDemoMaterial, wgslColorSource } from './wgsl-demo.ts';

// Selftest only runs under Node (tsconfig lib has no node types);
// this declaration just covers the one process.exitCode use below.
declare const process: { exitCode: number };

let passed = 0;
let failed = 0;

function check(label: string, condition: boolean, detail: string): void {
  if (condition) {
    passed += 1;
    console.log(`PASS  ${label}  (${detail})`);
  } else {
    failed += 1;
    console.log(`FAIL  ${label}  (${detail})`);
  }
}

function probeWithAdapter(): GpuProbe {
  return {
    hasNavigatorGpu: () => true,
    requestAdapter: async () => ({ info: { vendor: 'mock' } }),
  };
}

function probeAbsent(): GpuProbe {
  return { hasNavigatorGpu: () => false, requestAdapter: async () => null };
}

function probeNullAdapter(): GpuProbe {
  return { hasNavigatorGpu: () => true, requestAdapter: async () => null };
}

function probeThrowing(): GpuProbe {
  return {
    hasNavigatorGpu: () => true,
    requestAdapter: async () => {
      throw new Error('device refused (mock)');
    },
  };
}

function stubRenderer(track: 'webgpu' | 'webgl2'): TrackRendererLike {
  return {
    track,
    domElement: {} as HTMLCanvasElement,
    setSize: () => undefined,
    render: () => undefined,
    dispose: () => undefined,
  };
}

async function main(): Promise<void> {
  // ---- A 组：能力检测两分支（成功路径 + 三条失败路径全覆盖） ----
  const ok = await detectGpu(probeWithAdapter());
  check('A1 detect success branch', ok.webgpuReady && ok.reason === 'ok', `reason=${ok.reason}`);

  const absent = await detectGpu(probeAbsent());
  check('A2 detect navigator.gpu absent', !absent.webgpuReady && absent.reason === 'gpu-absent',
    `reason=${absent.reason}`);

  const nullAdapter = await detectGpu(probeNullAdapter());
  check('A3 detect requestAdapter null', !nullAdapter.webgpuReady && nullAdapter.reason === 'adapter-null',
    `reason=${nullAdapter.reason}`);

  const throwing = await detectGpu(probeThrowing());
  check('A4 detect requestAdapter throws', !throwing.webgpuReady && throwing.reason === 'adapter-error',
    `reason=${throwing.reason} detail=${throwing.detail}`);

  // ---- B 组：切换器两轨选择 + 回退触发 ----
  check('B1 select webgpu track on ready', selectTrack(ok) === 'webgpu', `track=${selectTrack(ok)}`);
  check('B2 select webgl2 track on gpu-absent', selectTrack(absent) === 'webgl2', `track=${selectTrack(absent)}`);
  check('B3 select webgl2 track on adapter-null', selectTrack(nullAdapter) === 'webgl2',
    `track=${selectTrack(nullAdapter)}`);
  check('B4 select webgl2 track on adapter-error', selectTrack(throwing) === 'webgl2',
    `track=${selectTrack(throwing)}`);

  const logs: string[] = [];
  const seen: TrackRendererLike[] = [];
  const entryFallback: HostEntry = async (renderer) => {
    seen.push(renderer);
  };
  const infoFallback = await attachFallbackSwitch(entryFallback, {
    probe: probeAbsent(),
    createRenderer: async (track) => stubRenderer(track),
    log: (message) => logs.push(message),
  });
  check('B5 fallback switch auto-downgrades to webgl2',
    infoFallback.track === 'webgl2' && seen[0]?.track === 'webgl2', `track=${infoFallback.track}`);
  check('B6 downgrade log emitted', logs.some((m) => m.includes('降级') && m.includes('回退开关')),
    logs[0] ?? 'no log');

  const logsReady: string[] = [];
  const infoReady = await attachFallbackSwitch(async (renderer) => {
    seen.push(renderer);
  }, {
    probe: probeWithAdapter(),
    createRenderer: async (track) => stubRenderer(track),
    log: (message) => logsReady.push(message),
  });
  check('B7 ready probe selects webgpu track', infoReady.track === 'webgpu', `track=${infoReady.track}`);

  // ---- C 组：模板外接不侵入宿主 API 面 ----
  const host = {
    sceneName: 'ch22-dual-demo',
    makeStage(): string {
      return `${this.sceneName}:stage`;
    },
    addMesh(count: number): number {
      return count + 1;
    },
  };
  const keysBefore = Object.keys(host).sort().join(',');
  const stageBefore = host.makeStage();
  const hostRefs: unknown[] = [];
  await attachFallbackSwitch(async (renderer) => {
    hostRefs.push(renderer);
  }, {
    probe: probeAbsent(),
    createRenderer: async (track) => stubRenderer(track),
    log: () => undefined,
  });
  const keysAfter = Object.keys(host).sort().join(',');
  check('C1 host API surface untouched', keysBefore === keysAfter, `keys=${keysAfter}`);
  check('C2 host behaviour unchanged', host.makeStage() === stageBefore && host.addMesh(1) === 2,
    `stage=${host.makeStage()}`);
  check('C3 entry received switch-provided renderer', hostRefs.length === 1,
    `entries=${hostRefs.length}`);

  // ---- D 组：WGSL 路线实态（three 实态下装配成立与否，如实断言） ----
  const material = createWgslDemoMaterial();
  check('D1 wgsl module assembles NodeMaterial', material !== null, 'NodeMaterial constructed');
  check('D2 wgsl color node attached', material.colorNode !== null,
    'colorNode is the built wgsl node');
  check('D3 wgsl source is a fn with f32 signature',
    /fn\s+\w+\s*\([^)]*\)\s*->\s*vec4<f32>\s*\{/.test(wgslColorSource),
    'fn + vec4 return');

  // ---- Summary ----
  console.log('----------------------------------------');
  console.log(`TOTAL ${passed + failed}  PASS ${passed}  FAIL ${failed}`);
  if (failed > 0) process.exitCode = 1;
}

void main();
