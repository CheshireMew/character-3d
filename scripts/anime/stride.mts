/** Retarget Anime Pilot's world-space limb solver to the Form3D rest mesh. */
import {THREE} from "./three.mjs";
import {skeleton} from "./pattern_bones.mts";
import {buildRig,ARMS_DOWN} from "./pattern_rig.mts";
import {Figure,ALL} from "./pattern_poser.mts";
import {FINGERS,restPose} from "./pattern_fingers.mts";
import {prepare} from "./gait.mts";
const {Vector3,Quaternion}=THREE;

export function stride(config,bone,native){
    const {g,motion,cycles,travel,fps}=prepare(config);
    const {root,bones}=skeleton();
    const figure=new Figure(buildRig(root,bones,[]));
    const hips=bone("pelvis"),start=hips.position.clone();
    const unit=native?bone("spine_01").position.length()/Math.hypot(.110,.008):1;
    const back=hips.parent.getWorldQuaternion(new Quaternion()).invert();
    const correction=new Map();
    // In the exported Form3D rest mesh the arms already hang down and the
    // fingers already curl. Figure solves absolute rotations from a T-pose.
    for(const [side,tag] of [[1,"l"],[-1,"r"]]){
        const arm=new Quaternion().setFromAxisAngle(new Vector3(0,0,1),-side*ARMS_DOWN*Math.PI/180);
        for(const part of ["upperarm","lowerarm","hand"])correction.set(part+"_"+tag,arm.clone().invert());
        const fingers=restPose(side);
        for(const [f,n] of FINGERS.entries())for(let k=0;k<3;k++){
            correction.set(n+"_0"+(k+1)+"_"+tag,arm.clone().multiply(fingers[f][k]).invert());
        }
    }
    const joints=ALL.map(n=>{
        const joint=figure.joint(n);
        const basis=native?correction.get(n)??new Quaternion():joint.rest;
        return {bone:bone(n),joint,basis,world:new Quaternion()};
    });
    const byBone=new Map(joints.map(j=>[j.bone,j]));
    const speed=g.speed*unit;
    function update(t){
        const body=motion.at(t%g.cycle);
        figure.pose(body);
        const shift=new Vector3(...body.hips).multiplyScalar(unit);
        if(travel)shift.z+=speed*t;
        hips.position.copy(start).add(shift.applyQuaternion(back));
        for(const j of joints)j.world.copy(j.joint.turn).multiply(j.basis);
        for(const j of joints){
            const parent=byBone.get(j.bone.parent);
            const q=j.bone.quaternion;
            if(parent)q.copy(parent.world).invert();
            else q.copy(back);
            q.multiply(j.world).normalize();
        }
    }
    return {update,bones:[...byBone.keys()],hips,duration:cycles*g.cycle,fps,pace:g.name,speed,travel};
}
