/**
 * 【实验性】WebGPU 专属：最小 WGSL 示例（专题小节位）。
 *
 * 路线：three 实态下的 wgslFn（three/tsl 导出）装配 NodeMaterial，
 * 只可跑在 WebGPURenderer 增强轨；WebGL2 基线轨不加载本模块材质，
 * 入口 main.ts 按 SwitchInfo.track 分流，降级后走标准材质。
 * 版本口径：WebGPU/WGSL 属 version-lock verified=pending 条目，
 * 本文件与全书源码一致，零版本号字面量。
 */
import { vec3, wgslFn } from 'three/tsl';
import { NodeMaterial } from 'three/webgpu';

/** 最小 WGSL 源码：把基色往暗色调一档（WGSL fn 语法形态对照 GLSL 版） */
export const wgslColorSource = `
fn wgslDemoColor(baseColor: vec3<f32>) -> vec4<f32> {
  let dimmed = baseColor * vec3<f32>(0.5, 0.5, 0.6);
  return vec4<f32>(dimmed, 1.0);
}
`;

export function buildWgslColorNode(): unknown {
  const demoFn = wgslFn(wgslColorSource);
  return demoFn({ baseColor: vec3(0.9, 0.6, 0.2) });
}

export function createWgslDemoMaterial(): NodeMaterial {
  const material = new NodeMaterial();
  material.colorNode = buildWgslColorNode() as NodeMaterial['colorNode'];
  return material;
}
