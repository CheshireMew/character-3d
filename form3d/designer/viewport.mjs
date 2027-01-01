import * as T from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

// Form3D keeps positions in millimetres, with Z up and the face pointing along −Y.
const yaw = { front: 0, three: Math.PI / 4, side: Math.PI / 2, back: Math.PI };
const modes = { color: 0, clay: 1, wire: 2 };

export function unpack(value, Type = Float32Array) {
  if (value instanceof Type) return value;
  if (Uint8Array.fromBase64) return new Type(Uint8Array.fromBase64(value).buffer);
  const raw = atob(value);
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Type(bytes.buffer);
}

// UV seams duplicate vertices. Compute the normals on the original connectivity,
// then copy the shared normal to each UV corner without welding real hard edges.
function sharedNormals(geometry, ids, eyeRim) {
  const first = new Map();
  const duplicates = [];
  const sharp = eyeRim && new Set(eyeRim);
  const remap = ids.map((source, i) => {
    // The inside of the socket must not flip the outside eyelid's normal.
    // These existing UV copies remain independent while picking keeps the original IDs.
    if (sharp?.has(source)) return i;
    if (!first.has(source)) first.set(source, i);
    else duplicates.push(i, first.get(source));
    return first.get(source);
  });
  const joined = new T.BufferGeometry();
  joined.setAttribute('position', geometry.attributes.position);
  joined.setIndex(
    new T.BufferAttribute(
      geometry.index.array.map((i) => remap[i]),
      1
    )
  );
  if (geometry.attributes.normal) joined.setAttribute('normal', geometry.attributes.normal);
  return () => {
    joined.computeVertexNormals();
    const normal = joined.attributes.normal;
    for (let i = 0; i < duplicates.length; i += 2) {
      normal.copyAt(duplicates[i], normal, duplicates[i + 1]);
    }
    geometry.setAttribute('normal', normal);
  };
}

function geometryFor(part) {
  const geometry = new T.BufferGeometry();
  const position = new T.BufferAttribute(unpack(part.positions), 3);
  geometry.setAttribute('position', position.setUsage(T.DynamicDrawUsage));
  geometry.setIndex(new T.BufferAttribute(unpack(part.indices, Uint32Array), 1));
  for (const [key, attribute, size] of [
    ['uv', 'uv', 2],
    ['colors', 'color', 4],
    ['normals', 'normal', 3],
  ]) {
    if (!part[key]) continue;
    const array = unpack(part[key]);
    if (array.length !== position.count * size) throw Error(part.name + ' 的 ' + key + ' 与顶点数量不符');
    geometry.setAttribute(attribute, new T.BufferAttribute(array, size));
  }
  const sources = part.sourceIds && unpack(part.sourceIds, Uint32Array);
  if (sources && sources.length !== position.count) throw Error(part.name + ' 的接缝映射与顶点数量不符');
  const compute = sources ? sharedNormals(geometry, sources, part.eyeRim) : () => geometry.computeVertexNormals();
  if (!part.normals) compute();
  geometry.attributes.normal.setUsage(T.DynamicDrawUsage);
  geometry.computeBoundingBox();
  return { geometry, compute, sources };
}

const vertexShader = `
  #ifdef ANIMATED
    #include <common>
    #include <morphtarget_pars_vertex>
    #include <skinning_pars_vertex>
  #endif
  uniform vec4 jaw;
  centroid varying vec2 texCoord;
  centroid varying vec4 tint;
  centroid varying vec3 viewNormal;
  varying vec3 portrait;
  #ifdef FACE_DEPTH
    centroid varying float sampleDepth;
  #endif
  void main() {
    texCoord = uv;
    #ifdef ANIMATED
      vec3 rest = vec3(position.x, -position.z, position.y);
    #else
      vec3 rest = position;
    #endif
    portrait = jaw.w > 0.0 ? (rest - jaw.xyz) / jaw.w : vec3(1.0);
    #ifdef USE_COLOR_ALPHA
      tint = color;
    #elif defined(USE_COLOR)
      tint = vec4(color,1.);
    #else
      tint = vec4(1.0);
    #endif
    #ifdef ANIMATED
      #include <beginnormal_vertex>
      #include <morphnormal_vertex>
      #include <skinbase_vertex>
      #include <skinnormal_vertex>
      #include <begin_vertex>
      #include <morphtarget_vertex>
      #include <skinning_vertex>
      viewNormal = normalMatrix * objectNormal;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(transformed, 1.0);
    #else
      viewNormal = normalMatrix * normal;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    #endif
    #ifdef FACE_DEPTH
      sampleDepth = 0.5 * (gl_Position.z / gl_Position.w + 1.0);
    #endif
  }
`;

// Camera-relative light keeps the side and back readable. Texture sampling and
// lighting are linear, with a single conversion to the display colour space.
const fragmentShader = `
  centroid varying vec2 texCoord;
  centroid varying vec4 tint;
  centroid varying vec3 viewNormal;
  varying vec3 portrait;
  #ifdef FACE_DEPTH
    centroid varying float sampleDepth;
  #endif
  uniform int style;
  uniform int surface;
  uniform vec3 base;
  uniform bool textured;
  uniform sampler2D albedo;
  uniform float opacity;
  uniform float cutoff;
  uniform float metallic;
  uniform float roughness;
  uniform bool blend;

  void main() {
    #ifdef FACE_DEPTH
      // Very thin oral cavity walls can extrapolate depth outside a covered
      // sample and show through the cheek. Use the covered centroid instead.
      gl_FragDepth = style < 2 ? sampleDepth : gl_FragCoord.z;
    #endif
    vec4 paint = vec4(base, opacity) * tint;
    if (textured) paint *= texture2D(albedo, texCoord);
    if (paint.a < cutoff) discard;
    float alpha = blend ? paint.a : 1.0;

    vec3 N = viewNormal / max(length(viewNormal), 0.00001);
    if (N.z < 0.0) N = -N;
    float key = dot(N, normalize(vec3(-0.43, 0.60, 0.82)));
    float edge = pow(1.0 - clamp(N.z, 0.0, 1.0), 3.0);
    float light = 0.66 * smoothstep(-0.22, 0.76, key) + 0.34 * max(0.0, key);
    vec3 rgb;
    if (style == 3) {
      rgb = vec3(0.045, 0.072, 0.13);
      alpha *= 0.56;
    } else if (style > 0) {
      float value = 0.25 + 0.46 * max(0.0, key) + 0.075 * N.y + 0.09 * edge;
      rgb = vec3(0.98, 0.985, 1.0) * value;
      if (style == 2) rgb = mix(rgb, vec3(0.77, 0.82, 0.90), 0.55);
    } else {
      vec3 shade = vec3(0.53, 0.52, 0.64);
      if (surface == 1 || surface == 3) shade = vec3(0.79, 0.67, 0.69);
      if (surface == 2) shade = vec3(0.48, 0.44, 0.57);
      if (surface == 1) {
        float wrap = smoothstep(-0.57, 1.0, dot(N, normalize(vec3(-0.25, 0.46, 0.9))));
        light = mix(light, wrap, textured ? 0.54 : 0.31);
        // A painted face already carries the nose highlight. Ease the light
        // across the narrow central ridge, keeping the cheek and jaw volume.
        if (textured) {
          float ridge = (1.0 - smoothstep(0.02, 0.15, abs(portrait.x)))
            * smoothstep(0.02, 0.11, portrait.z) * (1.0 - smoothstep(0.28, 0.41, portrait.z))
            * smoothstep(0.18, 0.30, -portrait.y);
          light = mix(light, 0.68 + 0.23 * N.z + 0.06 * N.y, 0.78 * ridge);
        }
      }
      vec3 illumination = mix(shade, vec3(1.0, 0.994, 0.993), light);
      if (surface == 1 || surface == 3) {
        // The two meshes end at the same neck ring with different normals.
        // Use one soft under-chin shadow on both sides of that boundary.
        float neck = smoothstep(-0.12, -0.014, portrait.z)
          * (1.0 - smoothstep(0.008, 0.13, portrait.z))
          * (1.0 - smoothstep(0.19, 0.31, length(portrait.xy)));
        illumination = mix(illumination, vec3(0.83, 0.69, 0.68), neck);
        edge *= 1.0 - neck;
      }
      rgb = paint.rgb * illumination;
      float spec = pow(max(0.,dot(N,normalize(vec3(-0.21,0.30,1.)))), mix(116., 4., roughness));
      rgb = mix(rgb, rgb * (0.64 + 0.52 * edge), metallic)
        + spec * (1. - roughness) * mix(vec3(.13), paint.rgb * 1.8, metallic);
      if (surface == 2) {
        float gloss = 1.0 - smoothstep(0.025, 0.20, abs(N.y - 0.37));
        float strength = textured ? 0.042 * smoothstep(0.04, 0.23, 1.0 - roughness) : 0.095;
        rgb += vec3(0.93, 0.92, 1.0) * sqrt(paint.rgb) * strength * gloss * N.z * light;
      }
      rgb += vec3(0.095, 0.10, 0.15) * sqrt(paint.rgb) * edge;
    }
    gl_FragColor = vec4(rgb, alpha);
    #include <colorspace_fragment>
  }
`;

function appearance(part, texture, style, jaw) {
  const hair = /^(hair|scalp)(\.|$)/.test(part.name) || ['hair', 'scalp'].includes(part.region);
  const face = ['face', 'head'].includes(part.region) || ['face', 'head'].includes(part.name);
  const skin = face || part.region === 'body' || part.name === 'body';
  const blend = part.alpha === 'BLEND' || (part.opacity ?? 1) < 1;
  const uniforms = {
    style,
    jaw,
    surface: { value: hair ? 2 : face ? 1 : skin ? 3 : 0 },
    metallic: { value: part.metallic ?? 0 },
    roughness: { value: part.roughness ?? 0.75 },
    base: { value: new T.Color(part.color || '#ffffff') },
    textured: texture?.ready ?? { value: false },
    albedo: texture?.sampler ?? { value: null },
    opacity: { value: part.opacity ?? 1 },
    cutoff: { value: part.alpha === 'MASK' ? (part.cutoff ?? 0.5) : 0 },
    blend: { value: blend },
  };
  const shader = { vertexShader, fragmentShader, side: T.DoubleSide, vertexColors: !!part.colors };
  const material = new T.ShaderMaterial({
    ...shader,
    uniforms,
    transparent: blend,
    depthWrite: !blend,
    defines:
      skin || ['top', 'socks', 'skirt'].includes(part.name) || part.name.startsWith('wear.')
        ? { FACE_DEPTH: 1 }
        : {},
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1,
  });
  return { material, shader, uniforms, face, hair };
}

// The same lighting is used on the actual decoded GLB. Its own skin, morph
// channels, UVs and textures stay attached to the original glTF meshes.
export function shadePlayback(root, style) {
  const jaw = { value: new T.Vector4(0, 0, 0, 0) };
  const old = new Set();
  root.traverse((o) => {
    if (!o.isMesh) return;
    const src = o.material;
    const name = src.name || o.name;
    if (name === 'face' || name === 'head') {
      o.geometry.computeBoundingBox();
      const { min, max } = o.geometry.boundingBox;
      jaw.value.set((max.x + min.x) / 2, -(max.z + min.z) / 2, min.y, max.y - min.y);
    }
    const { material } = appearance(
      {
        name,
        colors: !!o.geometry.getAttribute('color'),
        color: src.color,
        opacity: src.opacity,
        alpha: src.transparent ? 'BLEND' : src.alphaTest > 0 ? 'MASK' : 'OPAQUE',
        cutoff: src.alphaTest,
        metallic: src.metalness,
        roughness: src.roughness,
      },
      src.map ? { ready: { value: true }, sampler: { value: src.map } } : null,
      style,
      jaw
    );
    material.name = name;
    material.defines.ANIMATED = 1;
    material.map = src.map;
    o.material = material;
    o.frustumCulled = false;
    old.add(src);
  });
  for (const src of old) src.dispose();
}

function createPart(part, texture, style, jaw) {
  const { geometry, compute, sources } = geometryFor(part);
  const { material, shader, uniforms, face, hair } = appearance(part, texture, style, jaw);
  const mesh = new T.Mesh(geometry, material);
  mesh.name = part.name;
  const lines = new T.Mesh(
    geometry,
    new T.ShaderMaterial({
      ...shader,
      uniforms: { ...uniforms, style: { value: 3 } },
      wireframe: true,
      transparent: true,
      depthWrite: false,
      forceSinglePass: true,
    })
  );
  lines.renderOrder = 1;
  mesh.add(lines);
  return { mesh, lines, compute, face, hair, sources, row: part };
}

function framing(parts, frame) {
  const all = new T.Box3(),
    head = new T.Box3(),
    hair = new T.Box3();
  for (const part of parts.values()) {
    const box = part.mesh.geometry.boundingBox;
    all.union(box);
    if (part.face) head.union(box);
    if (part.hair || /^wear\.(ears|head|pin|clip|hat)/.test(part.mesh.name)) hair.union(box);
  }
  if (all.isEmpty()) all.set(new T.Vector3(-1, -1, -1), new T.Vector3(1, 1, 1));
  const radius = Math.max(1, all.getSize(new T.Vector3()).length() * 1.6);
  const full = frame === 'body' || head.isEmpty();
  const box = full ? all : head.clone().union(hair);
  const center = box.getCenter(new T.Vector3());
  const size = box.getSize(new T.Vector3());
  const span = Math.max(size.x, size.y, 1);
  if (full) return { center, width: span * 1.13, height: size.z * 1.24, radius };

  const unit = Math.max(1, head.max.z - head.min.z);
  const top = box.max.z + unit * (frame === 'bust' ? 0.22 : 0.18);
  const lower = { face: 0.44, bust: 1.24, hair: 0.12 }[frame];
  const bottom = Math.max(
    all.min.z - unit * 0.1,
    Math.min(box.min.z - unit * 0.1, head.min.z - unit * lower)
  );
  center.z = (top + bottom) / 2;
  const width = Math.max(span + unit * 0.3, frame === 'bust' ? 1.95 * unit : 1.24 * unit);
  return { center, width, height: top - bottom, radius };
}

export function createViewport(host, { onPick, onView, onRender } = {}) {
  const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setClearColor(0, 0);
  const canvas = renderer.domElement;
  Object.assign(canvas.style, { display: 'block', width: '100%', height: '100%', cursor: 'grab' });
  host.prepend(canvas);

  const scene = new T.Scene();
  const camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
  camera.up.set(0, 0, 1);
  camera.position.set(0, -1000, 0);
  const controls = new OrbitControls(camera, canvas);
  controls.rotateSpeed = 0.62;
  controls.zoomToCursor = true;
  controls.minZoom = 0.2;
  controls.maxZoom = 24;
  const loader = new T.TextureLoader();
  const textures = new Map(),
    parts = new Map();
  const style = { value: modes.color };
  const jaw = { value: new T.Vector4(0, 0, 0, 0) };
  let focus = 'face',
    direction = 'front',
    fit = framing(parts, focus);
  let width = 0,
    height = 0,
    queued = 0,
    disposed = false;
  let revision = 0,
    loading = false,
    display = 'color';

  let playing = null;
  function stopPlayback() {
    const old = playing;
    playing = null;
    if (old) {
      old.close();
      invalidate();
    }
  }
  function play(clip) {
    stopPlayback();
    shadePlayback(clip.scene, style);
    playing = clip;
    invalidate();
  }
  function render() {
    queued = 0;
    if (disposed || !width || !height) return;
    if (playing) {
      const more = playing.tick();
      renderer.render(playing.scene, camera);
      if (!more) stopPlayback();
      else if (!playing.paused) invalidate();
    } else renderer.render(scene, camera);
    onRender?.(viewport);
  }

  function invalidate() {
    if (disposed || queued) return;
    queued = requestAnimationFrame(render);
  }

  function getTexture(url) {
    if (!url) return null;
    if (textures.has(url)) return textures.get(url);
    const entry = { sampler: { value: null }, ready: { value: false } };
    entry.loaded = new Promise((resolve) => {
      entry.map = loader.load(
        url,
        (map) => {
          entry.sampler.value = map;
          entry.ready.value = true;
          resolve();
        },
        undefined,
        () => resolve()
      );
    });
    entry.map.flipY = false;
    entry.map.colorSpace = T.SRGBColorSpace;
    entry.map.wrapS = entry.map.wrapT = T.RepeatWrapping;
    entry.map.anisotropy = T.MathUtils.clamp(renderer.capabilities.getMaxAnisotropy(), 1, 4);
    textures.set(url, entry);
    return entry;
  }

  function clearParts(keep = new Set(), reuse = new Set()) {
    for (const [name, { mesh, lines, row }] of parts) {
      if (reuse.has(row)) continue;
      parts.delete(name);
      scene.remove(mesh);
      mesh.geometry.dispose();
      mesh.material.dispose();
      lines.material.dispose();
    }

    for (const [url, entry] of textures) {
      if (keep.has(url)) continue;
      entry.map.dispose();
      textures.delete(url);
    }
  }

  function resize() {
    width = host.clientWidth;
    height = host.clientHeight;
    if (!width || !height) return;
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    if (renderer.getPixelRatio() !== ratio) renderer.setPixelRatio(ratio);
    if (canvas.width !== Math.floor(width * ratio) || canvas.height !== Math.floor(height * ratio)) {
      renderer.setSize(width, height, false);
    }
    const aspect = width / height;
    camera.top = Math.max(fit.height, fit.width / aspect) / 2;
    camera.bottom = -camera.top;
    camera.right = camera.top * aspect;
    camera.left = -camera.right;
    camera.updateProjectionMatrix();
    invalidate();
  }

  function viewDirection() {
    return camera.position.clone().sub(controls.target).normalize().toArray();
  }

  function view(name) {
    if (!Object.hasOwn(yaw, name)) return;
    direction = name;
    camera.position
      .set(Math.sin(yaw[name]), -Math.cos(yaw[name]), 0)
      .multiplyScalar(fit.radius)
      .add(controls.target);
    controls.update();
    camera.updateMatrixWorld();
    onView?.(name);
    invalidate();
  }

  function frame(name) {
    if (!['body', 'face', 'bust', 'hair'].includes(name)) return;
    focus = name;
    fit = framing(parts, focus);
    const axis = camera.position.clone().sub(controls.target).normalize();
    controls.target.copy(fit.center);
    camera.position.copy(fit.center).addScaledVector(axis, fit.radius);
    camera.far = fit.radius * 2;
    camera.zoom = 1;
    controls.update();
    camera.updateMatrixWorld();
    resize();
  }

  function zoom(factor) {
    if (!Number.isFinite(factor) || factor <= 0) return;
    camera.zoom = T.MathUtils.clamp(camera.zoom * factor, controls.minZoom, controls.maxZoom);
    camera.updateProjectionMatrix();
    invalidate();
  }

  function mode(name) {
    if (!Object.hasOwn(modes, name)) return;
    display = name;
    style.value = loading && name === 'color' ? modes.clay : modes[name];
    for (const { mesh, lines } of parts.values()) {
      lines.visible = mesh.material.polygonOffset = name === 'wire';
    }
    invalidate();
  }

  function updateJaw() {
    const head = parts.get('head') ?? parts.get('face');
    if (!head) return jaw.value.set(0, 0, 0, 0);
    const { min, max } = head.mesh.geometry.boundingBox;
    jaw.value.set((min.x + max.x) / 2, (min.y + max.y) / 2, min.z, max.z - min.z);
  }

  async function setScene(data, preserveCamera = false) {
    stopPlayback();
    const current = ++revision;
    clearParts(new Set(data.parts.map((p) => p.texture)), new Set(data.parts));
    for (const row of data.parts) {
      if (parts.has(row.name)) continue;
      const part = createPart(row, getTexture(row.texture), style, jaw);
      parts.set(row.name, part);
      scene.add(part.mesh);
    }
    updateJaw();
    loading = [...textures.values()].some((entry) => !entry.ready.value);
    mode(display);
    if (!preserveCamera) frame(focus);
    await Promise.all([...textures.values()].map((entry) => entry.loaded));
    if (disposed || revision !== current) return;
    const failed = [];
    for (const [url, entry] of textures) {
      if (entry.ready.value) continue;
      failed.push(url);
      entry.map.dispose();
      textures.delete(url);
    }
    loading = false;
    mode(display);
    cancelAnimationFrame(queued);
    render();
    if (failed.length) throw Error('角色贴图加载失败（' + failed.join('、') + '）');
  }

  function update(positions, normals = {}) {
    const changes = positions instanceof Map ? positions : Object.entries(positions);
    for (const [name, value] of changes) {
      const part = parts.get(name);
      if (!part) continue;
      const geo = part.mesh.geometry;
      const position = geo.attributes.position;
      const xyz = unpack(value);
      if (xyz.length !== position.array.length) throw Error(name + ' 的顶点数量发生了变化，请重新载入模型');
      position.array.set(xyz);
      position.needsUpdate = true;
      if (normals[name]) {
        const normal = geo.attributes.normal;
        normal.array.set(unpack(normals[name]));
        normal.needsUpdate = true;
      } else part.compute();
      geo.computeBoundingBox();
      geo.boundingSphere = null;
    }
    // Only explicit framing should change the camera during a drag.
    updateJaw();
    invalidate();
  }

  function project(point) {
    const p = new T.Vector3().fromArray(point).project(camera);
    return [((p.x + 1) * width) / 2, ((1 - p.y) * height) / 2];
  }

  controls.addEventListener('change', () => {
    camera.updateMatrixWorld();
    if (direction !== 'free') {
      const [x, y] = viewDirection();
      if (x * Math.sin(yaw[direction]) - y * Math.cos(yaw[direction]) < 0.999999) {
        direction = 'free';
        onView?.('free');
      }
    }
    invalidate();
  });

  const ray = new T.Raycaster();
  let alphaSample;
  function visibleHit({ object, face, barycoord, uv }) {
    const { cutoff, blend, albedo, opacity } = object.material.uniforms;
    if (!cutoff.value && !blend.value) return true;
    let alpha = opacity.value;
    const color = object.geometry.attributes.color;
    if (color) {
      alpha *=
        color.getW(face.a) * barycoord.x +
        color.getW(face.b) * barycoord.y +
        color.getW(face.c) * barycoord.z;
    }
    // A click through a cut-out hair card should reach the face behind it.
    const image = albedo.value?.image;
    if (image && uv) {
      if (!alphaSample) {
        const sample = document.createElement('canvas');
        sample.width = sample.height = 1;
        alphaSample = sample.getContext('2d', { willReadFrequently: true });
      }
      const x = Math.floor((uv.x - Math.floor(uv.x)) * image.width);
      const y = Math.floor((uv.y - Math.floor(uv.y)) * image.height);
      alphaSample.clearRect(0, 0, 1, 1);
      alphaSample.drawImage(image, x, y, 1, 1, 0, 0, 1, 1);
      alpha *= alphaSample.getImageData(0, 0, 1, 1).data[3] / 255;
    }
    return alpha >= (cutoff.value || 0.01);
  }
  function hit(x, y, names) {
    if (!width || !height) return null;
    ray.setFromCamera(new T.Vector2((x * 2) / width - 1, 1 - (y * 2) / height), camera);
    const list = names ? names.map((n) => parts.get(n)?.mesh).filter(Boolean) : scene.children;
    const result = ray.intersectObjects(list, false).find(visibleHit);
    if (!result) return null;
    const { object, face, point, uv, barycoord, faceIndex, normal } = result;
    const a = barycoord.toArray();
    const i = [face.a, face.b, face.c][a.indexOf(Math.max(...a))];
    const v = parts.get(object.name).sources?.[i] ?? i;
    return {
      name: object.name,
      point: point.toArray(),
      normal: (normal ?? face.normal).toArray(),
      uv: uv?.toArray() ?? null,
      faceIndex,
      vertex: v,
    };
  }
  function unproject(x, y, anchor = [0, 0, 0]) {
    const z = new T.Vector3(...anchor).project(camera).z;
    return new T.Vector3((2 * x) / width - 1, 1 - (2 * y) / height, z).unproject(camera).toArray();
  }
  let press = null;
  function down(e) {
    canvas.style.cursor = 'grabbing';
    press = e.isPrimary && e.button === 0 ? { x: e.clientX, y: e.clientY, id: e.pointerId } : null;
  }
  function move(e) {
    if (press && Math.hypot(e.clientX - press.x, e.clientY - press.y) > 4) press = null;
  }
  function up(e) {
    canvas.style.cursor = 'grab';
    const start = press;
    press = null;
    if (!onPick || start?.id !== e.pointerId || e.type !== 'pointerup') return;
    const rect = canvas.getBoundingClientRect();
    const pointer = new T.Vector2(
      (2 * (e.clientX - rect.left)) / rect.width - 1,
      1 - (2 * (e.clientY - rect.top)) / rect.height
    );
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects(scene.children, false).find(visibleHit);
    if (hit) {
      const { object, face, point, barycoord } = hit;
      const weights=barycoord.toArray();
      const i=[face.a,face.b,face.c][weights.indexOf(Math.max(...weights))];
      onPick(object.name, { point: point.toArray(), vertex: parts.get(object.name).sources?.[i] ?? i });
    }
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    stopPlayback();
    cancelAnimationFrame(queued);
    observer.disconnect();
    window.removeEventListener('resize', resize);
    controls.dispose();
    canvas.removeEventListener('pointerdown', down);
    canvas.removeEventListener('pointermove', move);
    canvas.removeEventListener('pointerup', up);
    canvas.removeEventListener('pointercancel', up);
    canvas.removeEventListener('webglcontextrestored', invalidate);
    clearParts();
    renderer.dispose();
    canvas.remove();
  }

  const viewport = {
    setScene,
    update,
    view,
    frame,
    zoom,
    mode,
    project,
    hit,
    unproject,
    viewDirection,
    dispose,
    play,
    stopPlayback,
    resumePlayback() {
      if (!playing) return;
      playing.resume();
      invalidate();
    },
    zoomLevel: () => camera.zoom,
    worldPerPixel: () => (camera.top - camera.bottom) / (Math.max(1, height) * camera.zoom),
  };
  canvas.addEventListener('pointerdown', down);
  canvas.addEventListener('pointermove', move);
  canvas.addEventListener('pointerup', up);
  canvas.addEventListener('pointercancel', up);
  canvas.addEventListener('webglcontextrestored', invalidate);
  const observer = new ResizeObserver(resize);
  observer.observe(host);
  window.addEventListener('resize', resize);
  resize();
  return viewport;
}
