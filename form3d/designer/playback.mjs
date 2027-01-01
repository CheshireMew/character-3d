import * as T from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

// Play the actual, checked delivery file. Skinned limbs and morphs are evaluated by the
// glTF animation mixer, never by morphing the editor image.
export async function openClip(blob, name, loop, onTime, onStop, options = {}) {
  const gltf = await new GLTFLoader().parseAsync(await blob.arrayBuffer(), '');
  const root = gltf.scene,
    scene = new T.Scene(),
    parent = new T.Group();
  parent.rotation.x = Math.PI / 2;
  parent.scale.setScalar(1000);
  parent.add(root);
  scene.add(parent);
  const mixer = new T.AnimationMixer(root);
  const clip = gltf.animations.find((a) => a.name === name);
  function dispose() {
    mixer.stopAllAction();
    mixer.uncacheRoot(root);
    const textures = new Set(),
      materials = new Set();
    root.traverse((o) => {
      o.geometry?.dispose();
      o.skeleton?.dispose();
      for (const mat of [].concat(o.material ?? [])) materials.add(mat);
    });
    for (const m of materials) {
      for (const t of Object.values(m)) if (t?.isTexture) textures.add(t);
      m.dispose();
    }
    for (const t of textures) {
      t.image?.close?.();
      t.dispose();
    }
  }
  if (!clip || clip.duration <= 0) {
    dispose();
    throw Error('文件中没有可播放的动作');
  }
  const action = mixer.clipAction(clip);
  action.setLoop(loop ? T.LoopRepeat : T.LoopOnce, loop ? Infinity : 1);
  action.clampWhenFinished = true;
  action.play();
  let elapsed = Math.min(options.start ?? 0, clip.duration);
  let previous = null;
  return {
    scene,
    tick() {
      const now = performance.now();
      if (previous !== null && !options.paused) elapsed += ((now - previous) * (options.rate ?? 1)) / 1000;
      previous = now;
      const t = loop ? elapsed % clip.duration : Math.min(clip.duration, elapsed);
      mixer.setTime(t);
      onTime(t);
      return loop || elapsed < clip.duration;
    },
    get paused() {
      return !!options.paused;
    },
    resume() {
      previous = null;
    },
    close() {
      dispose();
      onStop();
    },
  };
}
