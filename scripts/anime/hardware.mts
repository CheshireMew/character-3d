/** Replacements for the modelling calls used by coat.ts. Primitives use Y as the lathe axis. */
import {THREE,THREE_URL} from "./three.mjs";
import {tube} from "./pattern_bodymath.mts";
const {RoundedBoxGeometry}=await import(new URL("../examples/jsm/geometries/RoundedBoxGeometry.js",THREE_URL));
export const s={
    torus:(_name,d,w)=>new THREE.TorusGeometry(d/2,w/2,12,32).rotateX(-Math.PI/2),
    revolve:(_name,section)=>new THREE.LatheGeometry(section,32),
    box:(_name,x,z,y)=>[x,y,z],
    fillet:([x,y,z],r)=>new RoundedBoxGeometry(x,y,z,3,r),
    shade:(geometry,angle)=>{geometry.computeVertexNormals();return geometry},
    detail:(_steps,fn)=>fn()
};
export function branch(name,pts,diameter,tip){
    return tube(pts,(pts.length-1)*6,12,t=>diameter*.5*(1-t+tip*t));
}
export function stamp(g){
    if(!g.isBufferGeometry)return g;
    const {position,normal,uv}=g.attributes;
    return {position:Array.from(position.array),normal:Array.from(normal.array),uv:Array.from(uv.array),
        index:g.index?Array.from(g.index.array):Array.from({length:position.count},(_,i)=>i)};
}
