/**
 * ch22 能力检测模块 —— 回退开关的第一道工序。
 *
 * 四条路径全覆盖（selftest 注入模拟探针逐条断言）：
 *   1. navigator.gpu 存在且 requestAdapter 成功 —— WebGPU 增强轨就绪
 *   2. navigator.gpu 不存在 —— 不具备增强轨条件
 *   3. navigator.gpu 存在但 requestAdapter 返回 null —— 无可用适配器
 *   4. requestAdapter 抛异常（设备/驱动拒绝）—— 请求阶段失败
 *
 * 探针可注入：selftest 在纯 Node 环境运行，注入模拟探针断言全部分支；
 * 浏览器环境使用默认探针走真实 navigator.gpu。
 */
export type DetectReason = 'ok' | 'gpu-absent' | 'adapter-null' | 'adapter-error';

export interface GpuAdapterLike {
  readonly info?: unknown;
}

export interface GpuProbe {
  hasNavigatorGpu(): boolean;
  requestAdapter(): Promise<GpuAdapterLike | null>;
}

export interface GpuDetectResult {
  readonly webgpuReady: boolean;
  readonly reason: DetectReason;
  readonly detail: string;
}

interface GpuContext {
  requestAdapter(): Promise<unknown | null>;
}

function gpuOf(nav: unknown): GpuContext | null {
  const candidate = nav as { gpu?: GpuContext } | null;
  return candidate?.gpu ?? null;
}

/** 浏览器默认探针：真实 navigator.gpu */
export const browserProbe: GpuProbe = {
  hasNavigatorGpu(): boolean {
    return typeof navigator !== 'undefined' && gpuOf(navigator) !== null;
  },
  async requestAdapter(): Promise<GpuAdapterLike | null> {
    const gpu = typeof navigator === 'undefined' ? null : gpuOf(navigator);
    if (gpu === null) return null;
    const adapter = await gpu.requestAdapter();
    return adapter ? (adapter as GpuAdapterLike) : null;
  },
};

/** 能力检测：存在性判断在前，requestAdapter 的 null 与异常两条失败路径分别归档 */
export async function detectGpu(probe: GpuProbe = browserProbe): Promise<GpuDetectResult> {
  if (!probe.hasNavigatorGpu()) {
    return { webgpuReady: false, reason: 'gpu-absent', detail: 'navigator.gpu 不存在' };
  }
  let adapter: GpuAdapterLike | null;
  try {
    adapter = await probe.requestAdapter();
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    return { webgpuReady: false, reason: 'adapter-error', detail };
  }
  if (adapter === null) {
    return { webgpuReady: false, reason: 'adapter-null', detail: 'requestAdapter 返回 null' };
  }
  return { webgpuReady: true, reason: 'ok', detail: 'requestAdapter 成功' };
}
