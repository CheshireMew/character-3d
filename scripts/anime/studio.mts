// Anime Pilot (c) 2026 Andrew DiZenzo, MIT. See ../../LICENSE-anime-pilot.txt.
// Pose and shot definitions below come directly from tests/studio.ts.
// A user GLB stays on disk. Only posed positions and normals are sampled for each shot group.
import {THREE,loader,request} from "./three.mjs";
import {Knees} from "./knees.mts";
import {resolve} from "./layers.mts";
import {stride} from "./stride.mts";
import {readFileSync} from "node:fs";
const {Object3D,Bone,Quaternion,Vector3,Matrix4,Matrix3,AnimationMixer,LoopOnce}=THREE;
const spec=request();
const data=spec.bytes?Buffer.from(spec.bytes,"base64"):readFileSync(spec.source);
const header=JSON.parse(data.subarray(20,20+data.readUInt32LE(12)).toString());
if(header.buffers.some(b=>b.uri)) throw Error("Use a self-contained binary GLB");
// Materials are sourced by Form3D. The sampling process never opens remote textures.
const bin=data.readUInt32LE(12)+28;
const json={...header,images:[],textures:[],materials:[],meshes:header.meshes.map(m=>({...m,
    primitives:m.primitives.map(({material,...p})=>p)}))};
const GLTF=await loader();
json.buffers=[{byteLength:header.buffers[0].byteLength,uri:"data:application/octet-stream;base64,"+data.subarray(bin).toString("base64")}];
globalThis.ProgressEvent??=class { constructor(t,init){Object.assign(this,init)} };
const result=await new GLTF().parseAsync(json,"");
const her=result.scene;
her.updateMatrixWorld(true);
const alias = spec.bones??{};
function get(name){
    const hit=her.getObjectByName(alias[name]??name);
    if(!hit)throw Error("Missing object: "+name);
    return hit;
}
const head=spec.head||"Head", actor=her.getObjectByName(alias[head]??head);
const restHead=actor?.getWorldQuaternion(new Quaternion()).invert();
const nativeRig=header.asset.generator==="Form3D" &&
    ["calf_l","calf_r","knee_l_0","knee_l_1","knee_r_0","knee_r_1"].every(n=>her.getObjectByName(n));
const knees=spec.pilot||nativeRig?new Knees(her):null;
const ARMS_DOWN=spec.arms_down??60;
const bone=(name:string)=>{const b=get(name);if(!b.isBone)throw Error("Not a bone: "+name);return b};
const meshes=[];
her.traverse(m=>{
    if(!m.isMesh)return;
    const source=header.nodes[result.parser.associations.get(m)?.nodes];
    if(source?.name && !spec.source)m.name=source.name;
    if(!spec.only||spec.only.includes(m.name))meshes.push(m);
});
if(!meshes.length||new Set(meshes.map(m=>m.name)).size!==meshes.length)throw Error("Check mesh selection and unique names");
const listing=[],chunks=[],frames=[],shots=[];
const f32=(a)=>{const v=new Float32Array(a);if(!v.every(Number.isFinite))throw Error("Invalid float");chunks.push(Buffer.from(v.buffer))};
const vec=new Vector3(),m4=new Matrix4(),nmat=new Matrix3();
function sample(name){
    her.updateMatrixWorld(true);
    if(knees)knees.update();
    her.updateMatrixWorld(true);
    let pivot,axes,unit;
    if(actor){
        pivot=actor.getWorldPosition(new Vector3()).toArray();
        axes=new Matrix3().setFromMatrix4(new Matrix4().makeRotationFromQuaternion(
            actor.getWorldQuaternion(new Quaternion()).multiply(restHead))).toArray();
        unit=actor.getWorldScale(new Vector3()).x;
    }
    for(const mesh of meshes){
        const g=mesh.geometry,{position,normal,skinIndex,skinWeight,uv}=g.attributes;
        const color=g.attributes._pilot??g.attributes.color;
        const N=position.count;
        if(!normal)g.computeVertexNormals();
        if(!frames.length){
            const idx=new Uint32Array(g.index?g.index.array:Array.from({length:N},(_,i)=>i));
            listing.push({name:mesh.name,N,K:idx.length,style:mesh.userData?.form3d,base:header.materials?.[header.meshes[result.parser.associations.get(mesh)?.meshes]?.primitives[0]?.material]?.pbrMetallicRoughness?.baseColorFactor,art:!!(uv&&color)});
            chunks.push(Buffer.from(idx.buffer));
            if(uv&&color){
                const map=new Float32Array(N*6);
                for(let i=0;i<N;i++)map.set([uv.getX(i),uv.getY(i),color.getX(i),color.getY(i),color.getZ(i),color.itemSize>=4?color.getW(i):.375],i*6);
                f32(map);
            }
        }
        const out=new Float32Array(6*N);
        const matrices=mesh.isSkinnedMesh?mesh.skeleton.bones.map((b,i)=>new Matrix4()
            .multiplyMatrices(mesh.matrixWorld,mesh.bindMatrixInverse).multiply(b.matrixWorld)
            .multiply(mesh.skeleton.boneInverses[i]).multiply(mesh.bindMatrix)):null;
        for(let i=0;i<N;i++){
            if(matrices){
                m4.elements.fill(0);
                for(let j=0;j<4;j++){
                    const w=skinWeight.getComponent(i,j);
                    if(!w) continue;
                    const mat=matrices[skinIndex.getComponent(i,j)].elements;
                    for(let k=0;k<16;k++)m4.elements[k]+=mat[k]*w;
                }
            }else m4.copy(mesh.matrixWorld);
            vec.fromBufferAttribute(position,i);
            if(g.morphAttributes.position)for(const [j,target] of g.morphAttributes.position.entries()){
                const w=mesh.morphTargetInfluences[j]||0;
                if(w){const d=new Vector3().fromBufferAttribute(target,i);if(!g.morphTargetsRelative)d.sub(new Vector3().fromBufferAttribute(position,i));vec.addScaledVector(d,w)}
            }
            vec.applyMatrix4(m4).toArray(out,i*6);
            vec.fromBufferAttribute(g.attributes.normal,i).applyNormalMatrix(nmat.getNormalMatrix(m4)).toArray(out,i*6+3);
        }
        f32(out);
    }
    frames.push({name,pivot,axes,unit});
}
function report(){
    const h=Buffer.from(JSON.stringify({frames,meshes:listing,shots})), prefix=Buffer.alloc(4);
    prefix.writeUInt32LE(h.length);
    process.stdout.write(Buffer.concat([prefix,h,...chunks]));
}
const controls=()=>resolve(spec,her,get,bone);
function motion(){
    const {solver,driven}=controls();
    if(spec.gait && (spec.clip!==undefined || spec.duration!==undefined))
        throw Error("Use a gait, a clip, or a fixed duration");
    const walk=spec.gait?stride(spec.gait,bone,nativeRig):null;
    const vectors=[];
    if(walk){
        for(const b of walk.bones){
            if(driven.has(b))throw Error("Gait bone also controlled by swing: "+b.name);
            driven.set(b,[]);
        }
        vectors.push({b:walk.hips,path:"translation",values:[]});
        if(knees)for(const side of ["_l","_r"]){
            driven.set(bone("knee"+side+"_0"),[]);
            const b=bone("knee"+side+"_1");
            for(const path of ["translation","scale"])vectors.push({b,path,values:[]});
        }
    }
    const mixer=new AnimationMixer(her);
    const clip=spec.clip!==undefined?result.animations.find(c=>c.name===spec.clip):null;
    if(spec.clip!==undefined&&!clip)throw Error("Unknown clip "+spec.clip);
    if(clip){const act=mixer.clipAction(clip);act.setLoop(LoopOnce,1);act.clampWhenFinished=true;act.play()}
    const fps=spec.fps??walk?.fps??30,T=walk?.duration??spec.duration??clip?.duration;
    if(!(fps>=1&&fps<=240&&T>0&&T*fps<=36000))throw Error("Specify positive duration, fps and at most 36000 frames");
    const times=[],prev=new Vector3(),velocity=new Vector3(),feet=new Vector3(),root=spec.root?get(spec.root):her;
    let now=0;
    function tick(t,dt){
        if(clip)mixer.setTime(t);
        if(walk)walk.update(t);
        her.updateMatrixWorld(true);
        if(walk&&knees)knees.update();
        root.getWorldPosition(feet);
        if(dt>0 && t>0)velocity.subVectors(feet,prev).divideScalar(dt);
        if(walk){
            if(!spec.root&&walk.travel)feet.z+=walk.speed*t;
            velocity.set(0,0,walk.speed);
        }
        if(spec.velocity)velocity.fromArray(spec.velocity);
        prev.copy(feet);
        solver.update(feet,velocity,spec.gust??0,t,dt);
        her.updateMatrixWorld(true);
    }
    tick(0,1/fps);
    const n=Math.ceil(T*fps-1e-7);
    for(let i=0;i<=n;i++){
        const t=i===n?T:i/fps;
        while(t-now>1e-9){const dt=Math.min(.025,t-now);now+=dt;tick(now,dt)}
        times.push(t);
        for(const {b,path,values} of vectors)values.push(...(path==="scale"?b.scale:b.position).toArray());
        for(const [b,track] of driven){
            const q=b.quaternion.clone().normalize();
            if(!q.toArray().every(Number.isFinite))throw Error("Invalid rotation: "+b.name);
            if(track.length&&q.dot(new Quaternion().fromArray(track,track.length-4))<0)q.set(-q.x,-q.y,-q.z,-q.w);
            track.push(...q.toArray());
        }
    }
    const tracks=[...driven].map(([b,values])=>({name:b.name,index:result.parser.associations.get(b)?.nodes,values}));
    for(const {b,path,values} of vectors)tracks.push({name:b.name,index:result.parser.associations.get(b)?.nodes,path,values});
    console.log(JSON.stringify({times,tracks,pace:walk?.pace}));
}
async function review(){
    const want=k=>spec.sets.includes(k);
    const shoot=async (name,turned,y,high,up=0,x=0)=>shots.push({name,turned,y,high,up,x,frame:frames.length-1});
    const rest = new Map<Bone, Quaternion>();
    her.traverse((o: Object3D): void => { if (o instanceof Bone) { rest.set(o, o.quaternion.clone()); } });
    const positions=new Map([...rest.keys()].map(b=>[b,b.position.clone()]));
    let dynamics;
    const still = (): void => {
        rest.forEach((q,b)=>{ b.quaternion.copy(q); b.position.copy(positions.get(b)); });
        her.updateMatrixWorld(true);
        if(spec.settle)dynamics=controls();
    };
    const settle=()=>{
        if(!spec.settle)return;
        const steps=Math.ceil(spec.settle*60);
        if(!(steps>0 && steps<=600))throw Error("settle must be positive and at most 10 seconds");
        const pose=[...rest.keys()].filter(b=>!dynamics.driven.has(b)).map(b=>[b,b.quaternion.clone()]);
        const zero=new Vector3();
        for(let i=0;i<=steps;i++){
            for(const [b,end] of pose)b.quaternion.copy(rest.get(b)).slerp(end,Math.min(1,i/Math.min(18,steps)));
            her.updateMatrixWorld(true);
            dynamics.solver.update(zero,zero,0,i/60,1/60);
        }
    };
    /** Turn a bone about a direction in the world, in degrees. */
    const turn = (name: string, x: number, y: number, z: number, angle: number): void => {
        const b = bone(name), q = new Quaternion().setFromAxisAngle(new Vector3(x, y, z).normalize(), angle * Math.PI / 180), above = b.parent!;
        const world = q.multiply(b.getWorldQuaternion(new Quaternion()));
        b.quaternion.copy(above.getWorldQuaternion(new Quaternion()).invert().multiply(world)); b.updateMatrixWorld(true);
    };
    /** Arms as in the drawings: 76 degrees down, elbows a little bent. */
    const stand = (): void => { still(); for (const [t, s] of [["_l", -1], ["_r", 1]] as [string, number][]) { turn("upperarm" + t, 0, 0, 1, s * (76 - ARMS_DOWN)); turn("lowerarm" + t, 1, 0, 0, -8); } };


    if(spec.pilot||spec.stand)stand();else still();
    if(spec.settle && spec.clip!==undefined)throw Error("Use anime_physics to simulate a moving clip");
    settle();
    if(spec.clip!==undefined){
        const clip=result.animations.find(c=>c.name===spec.clip);
        if(!clip)throw Error("Unknown clip "+spec.clip);
        const mixer=new AnimationMixer(her);
        const act=mixer.clipAction(clip);act.setLoop(LoopOnce,1);act.clampWhenFinished=true;act.play();
        mixer.setTime(spec.time??0);
    }
    sample("stand");
    if (want("full")) { for (const [n, t] of [["front", 0], ["side", 90], ["back", 180], ["right", -90]] as [string, number][]) { await shoot(n, t, 985 * 0.000881, 2000 * 0.000881); } }
    if (want("bust")) { for (const t of [0, 90, 180, 45]) { await shoot("bust" + String(t), t, 1.442 + 100 * 0.0003, 0.60); } }
    if (want("face")) { for (const t of [0, 30, 45, 60, 75, 90, -45]) { await shoot("face" + String(t), t, 1.442 + 700 * 0.00016, 0.32); } }
    if (want("turn")) { for (let t = 0; t <= 150; t += 5) { await shoot("turn" + String(t).padStart(3, "0"), t, 1.442 + 0.075, 0.40); } }
    if (want("close")) {
        await shoot("hands", 80, 0.83, 0.34, 0, 0.0); await shoot("handfront", 0, 0.83, 0.34, 0, 0.25); await shoot("waist", 0, 0.96, 0.44); await shoot("waistleft", 60, 0.92, 0.50); await shoot("waistback", 180, 0.96, 0.44);
        await shoot("thigh", 75, 0.80, 0.50); await shoot("knees", 0, 0.52, 0.36); await shoot("kneeside", 60, 0.52, 0.36); await shoot("boots", 0, 0.19, 0.42, 0.10); await shoot("bootside", 90, 0.19, 0.42); await shoot("bootback", 200, 0.19, 0.42);
        await shoot("shoulder", 45, 1.30, 0.44); await shoot("sleeve", 90, 1.10, 0.62); await shoot("cuff", 60, 0.94, 0.30, 0, 0.1); await shoot("backtop", 180, 1.25, 0.56, 0.15);
    }
    if (want("poses")) {
        const round = async (name: string): Promise<void> => { settle(); sample(name); for (const t of [20, 110, 200, 290]) { await shoot(name + String(t), t, 0.90, 1.95, 0.06); } };
        still(); turn("thigh_l", 1, 0, 0, -55); turn("calf_l", 1, 0, 0, 80); turn("thigh_r", 1, 0, 0, 25); turn("calf_r", 1, 0, 0, 40); turn("spine_01", 1, 0, 0, 12);
        turn("upperarm_l", 1, 0, 0, 40); turn("lowerarm_l", 1, 0, 0, -60); turn("upperarm_r", 1, 0, 0, -45); turn("lowerarm_r", 1, 0, 0, -80);
        await round("run");
        still(); turn("upperarm_r", 0, 0, 1, -65); turn("upperarm_r", 0, 1, 0, 75); turn("spine_02", 0, 1, 0, 20); turn("upperarm_l", 0, 0, 1, -14); await round("reach");
        still(); turn("thigh_l", 1, 0, 0, -85); turn("calf_l", 1, 0, 0, 95); turn("thigh_r", 1, 0, 0, -30); turn("calf_r", 1, 0, 0, 90); turn("spine_01", 1, 0, 0, 20); await round("crouch");
        still(); turn("spine_01", 0, 1, 0, 25); turn("spine_03", 0, 1, 0, 25); turn("Head", 0, 1, 0, 30); turn("neck_01", 1, 0, 0, 15); await round("twist");
    }

    report();
}
if(spec.physics)motion();else await review();
