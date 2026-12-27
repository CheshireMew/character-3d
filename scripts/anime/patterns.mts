/** Source patterns as editable Form3D parts. Authoring in mm, Three calculations in metres.
 * Original models/* by Andrew DiZenzo (MIT, ../../LICENSE-anime-pilot.txt).
 */
import {THREE,request} from "./three.mjs";
import {Sculpt,HEAD,PLACES,ARMS_DOWN,curve,mix,smoothstep,clamp} from "./pattern_bodymath.mts";
import {buildHead,shadeFace,SKULL,PROFILE,sampleProfile} from "./pattern_head.mts";
import {bands} from "./paint.mts";
import * as hair from "./pattern_hair.mts";
import {buildCoat,coatChains,setHem,FOLDS} from "./pattern_coat.mts";
import {figureOf,TORSO,ARM,LEG,sampleFigure} from "./pattern_figure.mts";
import {buildTorso} from "./pattern_torso.mts";
import {EASE,FINGERS,FLAT,openPose} from "./pattern_fingers.mts";
import {shadeIn} from "./pattern_shade.mts";

const {Vector3,Bone}=THREE;
const spec=request(), chunks=[], parts=[], bones=new Map(), id=new Map(), skeleton=[];
const rig={bones,id,grips:[openPose(1,EASE),openPose(-1,EASE)]};
const fingerBind=new Map();
const xyz=([x,y,z])=>new Vector3(x,z,-y).multiplyScalar(.001);
const mm=v=>[1000*v.x,-1000*v.z,1000*v.y];
const hub=new Vector3(...PLACES.Head), pivot=xyz(spec.pivot_mm??[0,6,1446]), unit=spec.unit??1;
const toWorld=p=>p.clone().sub(hub).multiplyScalar(unit).add(pivot);
const design=a=>xyz(a).sub(pivot).divideScalar(unit).add(hub);
function write(name,role,shape,head=false){
    const g=shape.geometry(true);
    const {position,normal,uv,color,skinIndex,skinWeight}=g.attributes;
    if(!position.count)throw Error("Empty geometry: "+name);
    const coords=position.array;
    for(let k=0;k<coords.length;k+=3){
        const v=new Vector3().fromArray(coords,k);
        if(head)v.sub(hub).multiplyScalar(HEAD).add(hub);
        toWorld(v).toArray(coords,k);
    }
    parts.push({name,role,count:position.count,indices:g.index.count,unit:head?HEAD*unit:unit});
    for(const a of [g.index,position,normal,uv,color,skinIndex,skinWeight]){
        if(!a.array.every(Number.isFinite))throw Error("Invalid geometry in "+name);
        chunks.push(Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength));
    }
}
function joint(name,parent,p,hairBone=false){
    const b=new Bone();
    b.name=name;b.position.copy(p);b.updateMatrixWorld(true);
    bones.set(name,b);id.set(name,id.size);
    if(hairBone)p=p.clone().sub(hub).multiplyScalar(HEAD).add(hub);
    skeleton.push({name,parent,head_mm:mm(toWorld(p))});
}
function fingers(side,tag){
    const down=new THREE.Quaternion().setFromAxisAngle(new Vector3(0,0,1),-side*ARMS_DOWN*Math.PI/180);
    const open=rig.grips[side===1?0:1];
    for(const [i,name] of FINGERS.entries()){
        let parent="hand"+tag;
        for(let k=0;k<4;k++){
            const at=new Vector3(...FLAT[i][k]);
            if(k)at.sub(new Vector3(...FLAT[i][k-1]));
            at.x*=side;
            if(k)at.applyQuaternion(open[i][k-1]);
            at.applyQuaternion(down);
            const key=name+"_0"+(k+1)+tag,above=bones.get(parent);
            joint(key,parent,above.getWorldPosition(new Vector3()).add(at));
            const bone=bones.get(key);
            bone.position.copy(at);
            above.add(bone);bone.updateMatrixWorld(true);
            fingerBind.set(id.get(key),{bone,inverse:bone.matrixWorld.clone().invert()});
            parent=key;
        }
    }
}
// Form3D stores its mesh at rest. Move from the glove's fanned construction
// pose to the hanging pose using the authored per-joint weights exactly once.
function restHands(shape){
    const transforms=new Map();
    for(const [index,{bone,inverse}] of fingerBind){
        bone.updateWorldMatrix(true,false);
        transforms.set(index,bone.matrixWorld.clone().multiply(inverse));
        skeleton[index].head_mm=mm(toWorld(bone.getWorldPosition(new Vector3())));
    }
    const v=new Vector3(),m=new THREE.Matrix4(),identity=new THREE.Matrix4();
    for(let i=0;i<shape.position.length/3;i++){
        const j=i*4;
        if(!shape.joint.slice(j,j+4).some(b=>transforms.has(b)))continue;
        m.elements.fill(0);
        for(let k=0;k<4;k++){
            const a=transforms.get(shape.joint[j+k])??identity,w=shape.weight[j+k];
            for(let n=0;n<16;n++)m.elements[n]+=a.elements[n]*w;
        }
        v.fromArray(shape.position,i*3).applyMatrix4(m).toArray(shape.position,i*3);
        v.fromArray(shape.normal,i*3).transformDirection(m).toArray(shape.normal,i*3);
    }
}
function patternRig(){
    let prev=null;
    for(const name of ["pelvis","spine_01","spine_02","spine_03","neck_01","Head"]){
        joint(name,prev,new Vector3(...PLACES[name]));prev=name;
    }
    for(const [side,tag] of [[1,"_l"],[-1,"_r"]]){
        const mirror=new Vector3(side,1,1), shoulder=new Vector3(...PLACES.upperarm_l);
        for(const group of [["clavicle","upperarm","lowerarm","hand"],["thigh","calf","foot","ball","ball_leaf"]]){
            let parent=group[0]=="clavicle"?"spine_03":"pelvis";
            for(const name of group){
                const p=new Vector3(...PLACES[name+"_l"]);
                if(name==="lowerarm"||name==="hand")
                    p.sub(shoulder).applyAxisAngle(new Vector3(0,0,1),-ARMS_DOWN*Math.PI/180).add(shoulder);
                joint(name+tag,parent,p.multiply(mirror));parent=name+tag;
            }
        }
        if(spec.parts.includes("torso"))fingers(side,tag);
        const knee=bones.get("calf"+tag).position.clone();
        joint("knee"+tag+"_0","thigh"+tag,knee);
        joint("knee"+tag+"_1","knee"+tag+"_0",knee.clone().add(new Vector3(0,0,-.053)));
    }
    const chains=[...(spec.parts.includes("hair")?hair.hairChains():[]),...(spec.parts.includes("coat")?coatChains():[])];
    for(const {name,parent,points} of chains){
        points.forEach((p,i)=>joint(name+"_"+i,i===0?parent:name+"_"+(i-1),p,parent==="Head"));
    }
}
const tables={SKULL,PROFILE,TORSO,ARM,LEG,FOLDS};
for(const k of ["CAP_SIDE","CAP_FRONT","CAP_BACK","DRAPE","CUTS","OPEN","FRINGES","COMB",
                 "LOCK_IN","LOCK_OUT","LOCK_SIDE","FINE_IN","FINE_OUT"])tables[k]=hair[k];
async function pattern(){
    for(const [key,table] of Object.entries(spec.tables??{})){
        const original=tables[key];
        if(!Array.isArray(original)||!Array.isArray(table)||!table.length)throw Error("Check pattern table "+key);
        if(["CUTS","OPEN","FRINGES","COMB","LOCK_IN","LOCK_OUT"].includes(key)&&original.length!==table.length)
            throw Error("Check number of boundaries in "+key);
        if(["SKULL","PROFILE","TORSO","ARM","LEG","LOCK_SIDE","DRAPE"].includes(key)&&(table.length<2||table.some((r,i)=>i&&r[0]<=table[i-1][0])))
            throw Error("Heights must increase: "+key);
        if(key.startsWith("CAP_")&&(table.length<2||table.some((r,i)=>i&&r[0]>=table[i-1][0])))
            throw Error("Trace the cap from crown down: "+key);
        if(["FINE_IN","FINE_OUT"].includes(key)&&table.length<2)throw Error("A strand needs at least two points");
        if(key==="CUTS"||key==="FRINGES"){
            for(const edge of table)for(const field of ["shared","left","right"]){
                if(!Array.isArray(edge[field])||edge[field].some(p=>p.length!==2||!p.every(Number.isFinite)))throw Error("Check "+key+" "+field);
            }
        }else if(table.some(row=>!Array.isArray(row)||
                (key==="LOCK_IN"||key==="LOCK_OUT" ? ![2,3].includes(row.length) : row.length!==original[0].length)||
                !row.every(Number.isFinite)))
            throw Error("Check row in "+key);
        original.splice(0,original.length,...table);
    }
    sampleProfile();
    sampleFigure();
    hair.sampleSilhouette();
    setHem((spec.hem_mm??0)/1000);
    patternRig();
    const head=new Sculpt([]), locks=new Sculpt([]),fig=figureOf(rig);
    if(spec.parts.includes("face"))await buildHead(rig,head);
    if(spec.parts.includes("hair"))await hair.buildHair(rig,locks);
    if(head.position.length&&locks.position.length)await shadeFace(head,locks);
    if(head.position.length)write("Face","face",head,true);
    if(locks.position.length)write("Hair","hair",locks,true);
    const made={};
    for(const [name,fn] of [["Torso",buildTorso],["Legs",async(...args)=>(await import("./pattern_legs.mts")).buildLegs(...args)],["Coat",buildCoat]]){
        if(!spec.parts.includes(name.toLowerCase()))continue;
        const shape=new Sculpt([]);
        await fn(rig,fig,shape);
        if(name==="Torso")restHands(shape);
        made[name]=shape;
    }
    const shaded=["Coat","Legs","Torso"].filter(n=>made[n]).map(n=>({sculpt:made[n],power:n==="Coat"?1:.8}));
    const shadeBy=["Coat","Torso","Legs"].filter(n=>made[n]).map(n=>({sculpt:made[n],power:1}));
    if(locks.position.length)shadeBy.push({sculpt:locks,power:.6});
    if(shaded.length)await shadeIn(shaded,shadeBy);
    for(const [name,shape] of Object.entries(made))write(name,name.toLowerCase(),shape);
}
// Continuous front surface measured on the actual upstream torso, in design space.
function relief({width,height,x0,y0,pitch,front}){
    return (x,y,z)=>{
        const u=clamp((x-x0)/pitch,0,width-1.0001),v=clamp((y-y0)/pitch,0,height-1.0001);
        const i=Math.floor(u),j=Math.floor(v),k=j*width+i;
        return z-mix(mix(front[k],front[k+1],u-i),mix(front[k+width],front[k+width+1],u-i),v-j);
    };
}
function locks(){
    const {edges,spans,mode,chains=[],root="Head",relief:grid}=spec;
    const kind={back:0,fringe:1,side:2,cap:3,under:4}[mode];
    const field=grid?relief(grid):null;
    const jointIndex=name=>{const i=spec.names.indexOf(name);if(i<0)throw Error("Missing joint "+name);return i};
    const pointList=a=>a.map(design);
    const fit=a=>field?hair.layOn(field,a,(spec.gap_mm??7.5)*.001/unit):a;
    const evalAt=(list,t)=>t>=1?list[list.length-1].clone():curve(list,t);
    // Interpolate the common edge once. Both sides leave precisely the same 3D point.
    const cuts=edges.map(e=>{
        const path=fit(pointList(e.shared)), split=e.split??1;
        const sample=key=>{
            const branch=split<1?fit([path.at(-1).clone(),...pointList(e[key])]):[];
            if(branch.length)branch[0]=path.at(-1);
            return t=>t<=split?evalAt(path,t/split):evalAt(branch,(t-split)/(1-split));
        };
        return {left:sample("left"),right:sample("right"),part:[split,e.free??split+.1,1+(split===1?1:0)]};
    });
    const order=chains.map(c=>({...c,levels:c.points_mm.map(a=>design(a).y)}));
    const head=jointIndex(root),blend=(spec.blend_mm??45)*.001/unit;
    function down(chain,y,share,load){
        let left=share;
        for(let k=chain.levels.length-2;k>=0;k--){
            const w=left*smoothstep(chain.levels[k]+blend,chain.levels[k]-blend,y);
            load.add(jointIndex(chain.name+"_"+k),w);left-=w;
        }
        load.add(head,left);
    }
    for(let i=0;i<spans.length;i++){
        const a=cuts[i],b=cuts[i+1],span=spans[i],shape=new Sculpt([]);
        const [lo,hi]=span.range??[i/spans.length*2-1,(i+1)/spans.length*2-1];
        const along=hair.steps(0,1,spec.steps??(kind===1?34:60),spec.ease??1.15);
        const face=(c,t)=>a.right(t).lerp(b.left(t),(c+1)/2);
        const q=c=>mix(lo,hi,(c+1)/2);
        const hang=(c,t,p,load)=>{
            if(!order.length){load.add(head,1);return}
            if(order.length===1){down(order[0],p.y,1,load);return}
            let j=0;
            while(j+2<order.length&&q(c)>order[j+1].u)j++;
            const f=clamp((q(c)-order[j].u)/(order[j+1].u-order[j].u),0,1);
            down(order[j],p.y,1-f,load);down(order[j+1],p.y,f,load);
        };
        const side=kind===2?hair.yields:(kind===1?hair.aside:undefined);
        const part=[a.part,b.part].map((row,k)=>i+k===0||i+k===spans.length?[0,.05,1]:row);
        hair.build(rig,shape,{world:true,kind,face,across:hair.WIDE,along,part,hang,
            bend:(span.bend_mm??5.5)*.001/unit,thick:(span.thick_mm??5)*.001/unit,
            lift:(c,t)=>((span.camber_mm??0)*(1-c*c)+(span.lift_mm??0)*smoothstep(part[c<0?0:1][0],1,t))*.001/unit,
            around:(c,t)=>kind===1?face(c,t).x*10:kind===2?c:q(c)*1.8,aside:side});
        write(span.id,"hair",shape);
    }
}
if(spec.kind==="template"){
    console.log(JSON.stringify({sources:[{kind:"pilot_pattern",parts:["face","hair"],hem_mm:0,tables,bands}]}));
}else{
    if(spec.kind==="locks")locks();else await pattern();
    const h=Buffer.from(JSON.stringify({parts,skeleton})),prefix=Buffer.alloc(4);
    prefix.writeUInt32LE(h.length);
    process.stdout.write(Buffer.concat([prefix,h,...chunks]));
}
