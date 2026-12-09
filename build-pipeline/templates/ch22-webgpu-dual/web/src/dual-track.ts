/**
 * ch22 双轨切换器 —— WebGPURenderer 增强轨 / WebGLRenderer 基线轨。
 *
 * 两轨成对出现，任一分支不可省略：WebGPU 不可用时自动回 WebGL2 基线。
 * 本模块只负责「选轨」与「建轨」；检测与外层接入在 gpu-detect.ts 与
 * fallback-switch.ts，宿主组件的 API 面与内部实现零改动。
 */
import * as THREE from 'three';
import { WebGPURenderer } from 'three/webgpu';

export type TrackName = 'webgpu' | 'webgl2';

export interface TrackRendererLike {
  readonly track: TrackName;
  readonly domElement: HTMLCanvasElement;
  setSize(width: number, height: number): void;
  render(scene: THREE.Scene, camera: THREE.Camera): void;
  dispose(): void;
}

export interface TrackSelectInput {
  readonly webgpuReady: boolean;
  readonly reason: string;
}

/** 双轨选择：检测通过走 WebGPURenderer 增强轨，否则一律回 WebGLRenderer 基线轨 */
export function selectTrack(detection: TrackSelectInput): TrackName {
  return detection.webgpuReady ? 'webgpu' : 'webgl2';
}

/** 增强轨：WebGPURenderer（演进接口，仅实验性内容挂此轨） */
async function createWebgpuTrack(): Promise<TrackRendererLike> {
  const renderer = new WebGPURenderer({ antialias: true });
  await renderer.init();
  return {
    track: 'webgpu',
    domElement: renderer.domElement,
    setSize: (width, height) => renderer.setSize(width, height),
    render: (scene, camera) => {
      void renderer.renderAsync(scene, camera);
    },
    dispose: () => {
      void renderer.dispose();
    },
  };
}

/** 基线轨：WebGLRenderer，全书主线示例的最低公共基线 */
function createWebgl2Track(): TrackRendererLike {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  return {
    track: 'webgl2',
    domElement: renderer.domElement,
    setSize: (width, height) => renderer.setSize(width, height),
    render: (scene, camera) => renderer.render(scene, camera),
    dispose: () => renderer.dispose(),
  };
}

/** 按轨道建渲染器：两轨分支成对，回退路径与增强路径同源 */
export async function createTrackRenderer(track: TrackName): Promise<TrackRendererLike> {
  if (track === 'webgpu') {
    return createWebgpuTrack();
  }
  return createWebgl2Track();
}
