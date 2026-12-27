/** node scripts/anime/gait.mts <request.json> <motion.json>. Units m, Z up, forward -Y. */
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { GAITS, START, UPPER_ARM, footfall, poses, turned } from "./pilot.mts";

const zUp = ([x,y,z]: number[]) => [x,-z,y];
function rotation(angles: number[]) {
    const q = turned(angles);
    return [q.w,q.x,-q.z,q.y];
}
function finite(k: string, n: number, min: number, max: number) {
    if (!Number.isFinite(n) || n<min || n>max) throw new Error(k+" outside "+min+".."+max);
    return n;
}

export function prepare(config: Record<string, any>) {
    const {pace="Walk",fps=30,cycles=1,travel=false,params={},...unknown} = config;
    if (Object.keys(unknown).length || !Number.isInteger(cycles) || typeof travel!=="boolean") {
        throw new Error("Use pace, fps, cycles (integer), travel (boolean), params");
    }
    const preset = GAITS.find(g=>g.name.toLowerCase()===(pace+"_Loop").toLowerCase());
    if (!preset) throw new Error("Choose "+GAITS.map(g=>g.name.split("_")[0]).join(", "));
    finite("fps",fps,6,240);
    finite("cycles",cycles,1,100);
    const limits = {speed:[.1,12], cycle:[.35,2.5], stay:[.12,.65], bounce:[0,.15],
        sway:[0,.1], tilt:[0,20], sit:[0,.2], wide:[.02,.25], ahead:[.05,.7], nod:[0,12]};
    for (const [k,v] of Object.entries(params)) {
        if (!Object.hasOwn(limits,k)) throw new Error("Unknown parameter "+k);
        finite(k,v as number,limits[k][0],limits[k][1]);
    }
    const g = {...preset,...params};
    if (g.stay+g.land+g.leave[1]>=1) throw new Error("No time left for the swing");
    const motion=poses(g);
    return {g,motion,cycles,fps,travel};
}
export function sample(config: Record<string, any>) {
    const {g,motion,cycles,fps,travel}=prepare(config);
    // Sample the repeated interval, retaining the exact final loop boundary for NLA.
    const duration=cycles*g.cycle, samples=Math.ceil(duration*fps);
    const landing = [footfall(g,1),footfall(g,-1)];
    const frames=Array.from({length:samples+1},(_,i)=>{
        const t = i*duration/samples;
        const phase = (t/g.cycle)%1;
        const b = motion.at(phase*g.cycle);
        const offset = zUp(b.hips);
        if (travel) offset[1]-=t*g.speed;
        const joints = {pelvis:rotation(b.pelvis), chest:rotation(b.chest), head:rotation(b.head)};
        const legs = b.feet.map((foot,i)=>{
            const s=i===0?1:-1, yaw=s*foot.out;
            const p=zUp(foot.p);
            if (travel) p[1]-=t*g.speed;
            const since=(phase+1-landing[i]/g.cycle)%1;
            const [, ,sole,reach]=motion.legs(phase+START,s);
            return {ankle:p, foot:rotation([foot.heel,yaw,0]), toes:rotation([foot.toes,yaw,0]),
                yaw, stance:since<=g.stay, sole, reach};
        });
        const arms=[b.left,b.right].map(h=>({
            upper:zUp(h.elbow), lower:zUp(h.p.map((v,i)=>v-UPPER_ARM*h.elbow[i])), curl:h.curl
        }));
        return {time:t, offset, joints, legs, arms};
    });
    return {format:"character-3d-gait-1", axes:"Z up, -Y forward, metres, WXYZ", pace:g.name,
        fps, duration, cycle:g.cycle, speed:g.speed, travel, landing, frames};
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
    const [, ,input,out]=process.argv;
    const data=sample(JSON.parse(readFileSync(input,"utf8").replace(/^\uFEFF/,"")));
    const json=JSON.stringify(data,(_,v)=>{
        if(typeof v==="number" && !Number.isFinite(v)) throw new Error("Non-finite motion");
        return v;
    });
    writeFileSync(out,json,{flag:"wx"});
    console.log(JSON.stringify({out,pace:data.pace,frames:data.frames.length,duration:data.duration}));
}
