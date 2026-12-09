/**
 * ch22 回退开关 —— 全书通用模板（外层接入形态）。
 *
 * 接入方式：attachFallbackSwitch(入口)，开关内部完成能力检测 + 双轨选择，
 * 宿主组件只提供一个入口函数，API 面与内部实现零改动。
 * 标识符口径：enableWebGPUFallback / attachFallbackSwitch（camelCase）；
 * 注释与日志词面用中文原词「回退开关」，「降级」仅作动作/日志词。
 */
import { browserProbe, detectGpu, type GpuDetectResult, type GpuProbe } from './gpu-detect.ts';
import {
  createTrackRenderer,
  selectTrack,
  type TrackName,
  type TrackRendererLike,
} from './dual-track.ts';

export interface SwitchInfo {
  readonly track: TrackName;
  readonly reason: GpuDetectResult['reason'];
  readonly detail: string;
}

export type HostEntry = (renderer: TrackRendererLike, info: SwitchInfo) => Promise<void> | void;

export interface FallbackOptions {
  /** 注入能力检测探针（selftest 用模拟探针，浏览器默认走真实 navigator.gpu） */
  probe?: GpuProbe;
  /** 注入渲染器工厂（selftest 用桩件，浏览器默认双轨真实构建） */
  createRenderer?: (track: TrackName) => Promise<TrackRendererLike>;
  log?: (message: string) => void;
}

/**
 * 回退开关：包住能力检测 + 双轨选择，入口函数拿到选好的渲染器直接用。
 * 宿主组件不感知检测细节，也不改任何既有 API 面。
 */
export async function attachFallbackSwitch(
  entry: HostEntry,
  options: FallbackOptions = {},
): Promise<SwitchInfo> {
  const log = options.log ?? ((message: string) => console.log(message));
  const detection = await detectGpu(options.probe ?? browserProbe);
  const track = selectTrack(detection);
  if (detection.reason === 'ok') {
    log('回退开关：WebGPU 增强轨就绪，走 WebGPURenderer');
  } else {
    log(`回退开关：WebGPU 不可用（${detection.detail}），自动降级到 WebGLRenderer 基线轨`);
  }
  const createRenderer = options.createRenderer ?? createTrackRenderer;
  const renderer = await createRenderer(track);
  const info: SwitchInfo = { track, reason: detection.reason, detail: detection.detail };
  await entry(renderer, info);
  return info;
}

/** 模板别名：全书示例工程统一用这个函数名挂回退开关 */
export const enableWebGPUFallback = attachFallbackSwitch;
