/**
 * ch22 webgpu-dual 入口 —— 回退开关接入双轨切换器的完整示例。
 * WebGPU 增强轨挂【实验性】WGSL 材质；基线轨走标准材质，同一场景两轨可跑。
 */
import * as THREE from 'three';
import { attachFallbackSwitch } from './fallback-switch.ts';
import { createWgslDemoMaterial } from './wgsl-demo.ts';

const status = document.getElementById('status') ?? document.body;
const app = document.getElementById('app') ?? document.body;

function buildScene(trackMaterial: THREE.Material): { scene: THREE.Scene; camera: THREE.PerspectiveCamera } {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x101623);
  const camera = new THREE.PerspectiveCamera(55, 1, 0.1, 20);
  camera.position.set(0, 1.2, 3.2);
  camera.lookAt(0, 0.4, 0);

  const box = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), trackMaterial);
  box.position.y = 0.5;
  scene.add(box);
  const ground = new THREE.Mesh(
    new THREE.BoxGeometry(3, 0.1, 3),
    new THREE.MeshStandardMaterial({ color: 0x2a3550 }),
  );
  scene.add(ground);
  scene.add(new THREE.AmbientLight(0xffffff, 0.6));
  const key = new THREE.DirectionalLight(0xffffff, 1.2);
  key.position.set(2, 3, 1.5);
  scene.add(key);
  return { scene, camera };
}

function resize(rendererLike: { domElement: HTMLCanvasElement; setSize(w: number, h: number): void }): void {
  const width = app.clientWidth || 640;
  const height = app.clientHeight || 480;
  rendererLike.setSize(width, height);
}

await attachFallbackSwitch(async (rendererLike, info) => {
  const experimental = info.track === 'webgpu'
    ? createWgslDemoMaterial()
    : new THREE.MeshStandardMaterial({ color: 0x9a6a3f });
  const { scene, camera } = buildScene(experimental);

  rendererLike.domElement.style.display = 'block';
  app.appendChild(rendererLike.domElement);
  resize(rendererLike);
  window.addEventListener('resize', () => resize(rendererLike));

  const trackName = info.track === 'webgpu' ? 'WebGPU 增强轨' : 'WebGL2 基线轨（回退）';
  const materialNote = info.track === 'webgpu' ? ' · WGSL 材质（实验性）' : '';
  status.textContent = `当前轨道：${trackName}${materialNote} · 检测：${info.reason}`;

  const render = () => {
    rendererLike.render(scene, camera);
    requestAnimationFrame(render);
  };
  render();
});
