/** Evaluate the same Springs instance on sampled Blender FK drivers. */
import {THREE,request} from "./three.mjs";
import {resolve} from "./layers.mts";
const {Bone,Group,Vector3,Quaternion,Mesh,BufferGeometry,Float32BufferAttribute}=THREE;
const job=request(),model=new Group();
function get(name){
    const part=model.getObjectByName(name);
    if(!part)throw Error("Missing driver "+name);
    return part;
}
function update(o,[x,y,z,w,i,j,k]){
    o.position.set(x,y,z);
    o.quaternion.set(i,j,k,w).normalize();
}
function add(name,xform,parent=model){
    const o=new Bone();
    o.name=name;
    update(o,xform);
    parent.add(o);
    return o;
}
for(const [n,m] of Object.entries(job.rest))add(n,m);
for(const [n,points] of Object.entries(job.surface)){
    const geo=new BufferGeometry();
    geo.setAttribute("position",new Float32BufferAttribute(points.flat(),3));
    const m=new Mesh(geo);
    m.name=n;model.add(m);
}
for(const [label,{anchor,offsets}] of Object.entries(job.lines)){
    let parent=get(anchor);
    offsets.forEach((m,i)=>{parent=add(label+"_"+i,m,parent)});
}
const {solver,driven}=resolve(job,model,get,get);
const inverse=new Map([...driven.keys()].map(b=>[b,b.quaternion.clone().invert()]));
const dt=job.dt,steps=Math.ceil(dt/.025),h=dt/steps,velocity=new Vector3(),feet=new Vector3(),previous=new Vector3();
for(const [index,frame] of job.frames.entries()){
    for(let i=0;i<steps;i++){
        const last=job.frames[Math.max(0,index-1)],t=(i+1)/steps;
        for(const [name,a] of Object.entries(last)){
            const b=get(name),m=frame[name];
            update(b,a);
            b.position.lerp(new Vector3(...m.slice(0,3)),t);
            b.quaternion.slerp(new Quaternion(m[4],m[5],m[6],m[3]),t);
        }
        model.updateMatrixWorld(true);
        if(job.root)get(job.root).getWorldPosition(feet);
        if(index)velocity.subVectors(feet,previous).divideScalar(h);
        previous.copy(feet);
        if(job.velocity)velocity.fromArray(job.velocity);
        solver.update(feet,velocity,job.gust??0,index*dt+i*h,h);
    }
    for(const [b,track] of driven){
        const q=new Quaternion().multiplyQuaternions(inverse.get(b),b.quaternion).normalize();
        const row=[q.w,q.x,q.y,q.z];
        if(!row.every(Number.isFinite))throw Error("Invalid quaternion: "+b.name);
        track.push(row);
    }
}
console.log(JSON.stringify(Object.fromEntries([...driven].map(([bone,track])=>[bone.name,track]))));
