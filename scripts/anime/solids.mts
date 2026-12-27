/** Adapter for the Z-up solid modelling operations used by the original garment patterns. */
import {existsSync,readFileSync} from "node:fs";
import {pathToFileURL} from "node:url";
import {THREE} from "./three.mjs";
import {tube} from "./pattern_bodymath.mts";
const cfg=new URL("../../local.json",import.meta.url);
const settings=existsSync(cfg)?JSON.parse(readFileSync(cfg,"utf8").replace(/^\uFEFF/,"")):{};
const installed="D:/Tools/form3d/solids/node_modules/manifold-3d/manifold.js";
const target=settings.manifold??(existsSync(installed)?installed:null);
const {default:factory}=await import(target?pathToFileURL(target).href:"manifold-3d");
const lib=await factory();
lib.setup();
const {Manifold:M,CrossSection:Profile}=lib;
const {Vector2,Vector3,CatmullRomCurve3}=THREE;
const xyz=v=>new Vector3(v.x,v.z,-v.y);
let detail=12;
class Path {
    points; closed;
    constructor(points,closed=false){this.points=points;this.closed=closed}
}
function plate(name,profile,h){
    return {name,profile,h,solid:profile.extrude(h),offset:[0,0,0]};
}
function poly(points,r=0){
    const p=new Profile(points.map(a=>[a.x,a.y]),"EvenOdd");
    return r?p.offset(-r,"Miter").offset(r,"Round",2,24):p;
}
function at(part,{x=0,y=0,z=0,rx=0,ry=0,rz=0}){
    if(rx||ry||rz)part.solid=part.solid.rotate(rx,ry,rz);
    part.solid=part.solid.translate(x,y,z);
    part.offset=[x,y,z];
    return part;
}
// Move the end contour inwards along its mitred normals. Keep the full-width
// side contour a bevel's height away. This also respects holes in the section.
function chamfer(part,requested,end){
    const {h,profile}=part;
    const width=Math.min(requested,h*(end==="all"?.48:.95));
    if(width<=0)return part;
    const inset=[];
    for(const loop of profile.toPolygons()){
        const n=loop.length;
        for(let i=0;i<n;i++){
            const p=new Vector2(...loop[i]);
            const a=p.clone().sub(new Vector2(...loop[(i+n-1)%n])).normalize();
            const b=new Vector2(...loop[(i+1)%n]).sub(p).normalize();
            const d=new Vector2(-a.y-b.y,a.x+b.x).multiplyScalar(width/Math.max(.45,1+a.dot(b)));
            inset.push([p,d]);
        }
    }
    const top=end!=="bottom",bottom=end!=="top",count=end==="all"?3:2;
    part.solid=profile.extrude(h,count-1).warp(v=>{
        if(v[2]>1e-8&&v[2]<h-1e-8){
            v[2]=bottom&&(!top||v[2]<h*.5)?width:h-width;
        }else if(v[2]<h*.5?bottom:top){
            let best=Infinity,delta;
            for(const [p,d] of inset){
                const dd=(p.x-v[0])**2+(p.y-v[1])**2;
                if(dd<best){best=dd;delta=d}
            }
            if(delta){v[0]+=delta.x;v[1]+=delta.y}
        }
    }).translate(part.offset);
    return part;
}
function wire(name,path,{diameter,closed=path.closed,fillet=0}){
    const pts=path.points.map(xyz),shape=[];
    for(let i=0;i<pts.length;i++){
        const p=pts[i],a=pts[(i+pts.length-1)%pts.length],b=pts[(i+1)%pts.length];
        if(fillet&&(closed||i>0&&i<pts.length-1)){
            const l=p.clone().lerp(a,Math.min(.45,fillet/p.distanceTo(a)));
            const r=p.clone().lerp(b,Math.min(.45,fillet/p.distanceTo(b)));
            shape.push(...new THREE.QuadraticBezierCurve3(l,p,r).getPoints(4));
        }else shape.push(p);
    }
    return {name,mesh:tube(shape,Math.max(12,(shape.length-1)*(fillet?2:4)),detail,()=>diameter*.5,closed)};
}
export const s={
    Profile,Path,poly,at,wire,chamfer,extrude:plate,
    detail(n,fn){
        const prev=detail;
        detail=n||12;
        if(fn)try{return fn()}finally{detail=prev}
    },
    spline(points,closed=false){
        if(!closed)return new Path(points);
        const path=new CatmullRomCurve3(points,true);
        return poly(path.getPoints(points.length*detail).slice(0,-1));
    },
    hull:(name,points)=>({name,solid:M.hull(points.map(p=>p.toArray()))}),
    soften(part,by,angle){
        const mesh=part.solid.getMesh(),v=mesh.vertProperties,t=mesh.triVerts,pts=[];
        const pt=i=>new Vector3().fromArray(v,mesh.numProp*i);
        // Each convex plate loses the sharp corner where a pair of its faces meet.
        for(let i=0;i<t.length;i+=3){
            const row=[pt(t[i]),pt(t[i+1]),pt(t[i+2])];
            for(let k=0;k<3;k++){
                const p=row[k],a=row[(k+1)%3],b=row[(k+2)%3];
                const width=Math.min(by,.35*p.distanceTo(a),.35*p.distanceTo(b));
                pts.push(p.clone().addScaledVector(a.clone().sub(p).normalize(),width)
                    .addScaledVector(b.clone().sub(p).normalize(),width).toArray());
            }
        }
        part.solid=M.hull(pts);part.angle=angle;return part;
    },
    box(name,x,y,z){return {name,dims:[x,y,z],solid:M.cube([x,y,z],true).translate(0,0,z/2)}},
    fillet(part,r){
        const [x,y,z]=part.dims;
        part.solid=M.cube([x-2*r,y-2*r,z-2*r],true).minkowskiSum(M.sphere(r,12)).translate(0,0,z/2);
        part.angle=65;return part;
    },
    cut(part,...tools){for(const t of tools)part.solid=part.solid.subtract(t.solid);return part},
    intersect:(a,b)=>({name:a.name,solid:a.solid.intersect(b.solid)}),
    rect:(w,h,r=0)=>r?Profile.square([w-2*r,h-2*r],true).offset(r,"Round",2,24):Profile.square([w,h],true),
    ellipse:(w,h)=>Profile.circle(.5,32).scale([w,h]),
    atProfile:(p,{x=0,y=0})=>p.translate(x,y),
    subtractProfiles:(a,b)=>a.subtract(b),addProfiles:(a,b)=>a.add(b),
    offset:(p,d)=>p.offset(d,"Round",2,20),
    cylinder:(name,d,h)=>plate(name,Profile.circle(d/2,Math.max(16,detail)),h),
    torus(name,d,w){
        const p=Profile.circle(w/2,detail).translate(d/2,0);
        return {name,solid:p.revolve(detail*2),angle:90};
    }
};
export function stamp(part){
    if(part.mesh)return part.mesh;
    const m=part.solid.calculateNormals(0,part.angle??35).getMesh(0);
    if(!m.triVerts.length)throw Error("Empty solid: "+part.name);
    const position=[],normal=[],uv=[],v=m.vertProperties;
    for(let j=0;j<v.length;j+=m.numProp){
        position.push(v[j],v[j+2],-v[j+1]);normal.push(v[j+3],v[j+5],-v[j+4]);uv.push(0,0);
    }
    return {position,normal,uv,index:Array.from(m.triVerts)};
}
export function centred(part){
    const mesh=stamp(part);
    const bounds=new THREE.Box3().setFromArray(mesh.position),c=bounds.getCenter(new Vector3()).toArray();
    mesh.position=mesh.position.map((v,i)=>v-c[i%3]);
    return mesh;
}
