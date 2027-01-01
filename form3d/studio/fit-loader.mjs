// Headless geometry playback. Keep the original accessors, skin and morph
// targets. No texture pixels are read or rendered by this check.
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
import {readFileSync,openSync,readSync,closeSync} from 'node:fs';

function readAsset(file,prefix){
  if(!prefix)return readFileSync(file);
  // Load the proposed JSON chunk and stream the untouched BIN chunk into
  // its final location. No temporary copy of the model is needed.
  const header=Buffer.from(prefix.header,'base64');
  const bytes=Buffer.allocUnsafe(header.readUInt32LE(8));
  header.copy(bytes);
  const fd=openSync(file,'r');
  try{
    let offset=header.length;
    while(offset<bytes.length){
      const n=readSync(fd,bytes,offset,bytes.length-offset,prefix.skip+offset-header.length);
      if(!n)throw Error('Source changed while loading live fit');
      offset+=n
    }
  }finally{closeSync(fd)}
  return bytes
}

export async function openGeometry(file,modules,prefix){
  const dir=join(modules,'node_modules');
  registerHooks({resolve(s,c,next){
    if(s==='three'||s.startsWith('three/addons/'))return {shortCircuit:true,url:pathToFileURL(join(dir,'three',
      s==='three'?'build/three.module.js':s.replace('three/addons/','examples/jsm/'))).href};
    return next(s,c)
  }});
  globalThis.self=globalThis;
  globalThis.createImageBitmap=async()=>({width:1,height:1,close(){}});
  const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
  const loader=new GLTFLoader(),bytes=readAsset(file,prefix);
  const json=JSON.parse(bytes.toString('utf8',20,20+bytes.readUInt32LE(12)));
  if(json.extensions?.VRMC_vrm){
    if(json.extensions.VRMC_vrm.specVersion!=='1.0')throw Error('VRM 1.0 required');
    const {VRMLoaderPlugin}=await import(pathToFileURL(join(dir,'@pixiv/three-vrm/lib/three-vrm.module.js')));
    loader.register(parser=>new VRMLoaderPlugin(parser))
  }else if(json.extensions?.VRM||/\.vrm$/i.test(file))throw Error('VRM 1.0 required');
  const buf=bytes.byteOffset===0&&bytes.byteLength===bytes.buffer.byteLength?bytes.buffer:
    bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength);
  const asset=await loader.parseAsync(buf,'');
  if(json.extensions?.VRMC_vrm&&!asset.userData.vrm)throw Error('VRM failed to initialize');
  return asset
}
