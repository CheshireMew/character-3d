// Presets from Anime Pilot main.ts (c) 2026 Andrew DiZenzo. MIT, ../../LICENSE-anime-pilot.txt.
import {Springs} from "./springs.mts";
export function resolve(spec,her,get,bone){
    const model=her, locks=["hair7","hair8"];
    function limb(a,b,r,tip){return {a:get(a),b:get(b),r,tip}}
    function chains(name){const out=[];model.traverse(o=>{if(o.isBone&&o.name.startsWith(name)&&o.name.endsWith("_0"))out.push(o.name.slice(0,-2))});return out}
    const automatic=()=>[
    { chains: chains("coat"), stiff: 15, loose: 9, damping: 0.50, air: 1.15, inertia: 0.29, weight: 5, limit: 0.19, clear: 0.026, open: true,
        inside: [limb("thigh_l", "calf_l", 0.080, 0.062), limb("thigh_r", "calf_r", 0.080, 0.062), limb("calf_l", "foot_l", 0.066, 0.059), limb("calf_r", "foot_r", 0.066, 0.059)] },
    { chains: chains("hair").filter((n: string): boolean => !locks.includes(n)), stiff: 17, loose: 9, damping: 0.60, air: 1.35, inertia: 0.32, weight: 18, limit: 0.26, guide: { depth: [-0.142, -0.196, -0.176, -0.148] } },
    { chains: locks, stiff: 25, loose: 15, damping: 0.68, air: 0.78, inertia: 0.15, weight: 6, limit: 0.19, lies: { on: get("Torso"), hold: [0.15, 0.70, 1, 1], loose: [0.014, 0.008, 0.006, 0.006], aside: [0.030, 0.022, 0.018, 0.018] } },
];
    const swings=spec.swings?spec.swings.map(group=>{
        const g={...group};
        for(const key of ["inside","outside"])if(g[key])g[key]=g[key].map(l=>limb(l.a,l.b,l.r,l.tip));
        if(g.lies)g.lies={...g.lies,on:get(g.lies.on)};
        if(g.glove)g.glove=get(g.glove);
        return g;
    }):spec.pilot?automatic():[];
    if(!swings.length)throw Error("Specify at least one swing group");
    // The original stops at the ankle. Allow real boots, armour and other volumes to
    // extend a preset without replacing its open skirt, guides and chest constraints.
    for(const [index,extra] of Object.entries(spec.contacts??{})){
        const layer=swings[Number(index)];
        if(!layer || !layer.inside)throw Error("Choose a swing group with inside volumes");
        if(extra.clear_mm!==undefined)layer.clear=extra.clear_mm*.001;
        if(extra.spare_mm!==undefined)layer.spare=extra.spare_mm*.001;
        for(const key of ["inside","outside"]){
            for(const entry of extra[key]??[]){
                (layer[key]??=[]).push(limb(entry.a,entry.b,entry.r_mm*.001,(entry.tip_mm??entry.r_mm)*.001));
            }
        }
    }
    const driven=new Map();
    for(const g of swings){
        if(!g.chains.length||![g.stiff,g.loose,g.damping,g.air,g.inertia,g.weight,g.limit].every(x=>Number.isFinite(x)&&x>=0))throw Error("Invalid swing coefficients");
        if(g.outside&&!g.inside)throw Error("outside requires inside");
        for(const l of [...(g.inside??[]),...(g.outside??[])]){
            if(!(l.r>0 && (l.tip??l.r)>0))throw Error("Check collider radius");
        }
        let count;
        for(const chain of g.chains){
            let b=bone(chain+"_0"),i=0;
            while(her.getObjectByName(chain+"_"+(i+1))){
                if(driven.has(b))throw Error("Duplicate driven joint "+b.name);
                driven.set(b,[]);
                const child=bone(chain+"_"+(++i));
                if(child.parent!==b||child.position.length()<1e-7)throw Error("Disconnected or zero length chain "+chain);
                b=child;
            }
            if(!i||g.inside&&count!==undefined&&count!==i)throw Error("Unequal or empty chain "+chain);
            count=i;
            for(const row of [g.guide?.depth,g.lies?.hold,g.lies?.loose,g.lies?.aside])if(row&&row.length!==i)throw Error("One constraint required per segment of "+chain);
        }
    }
    return {solver:new Springs(her,swings,get(spec.chest??"spine_03")),driven};
}
