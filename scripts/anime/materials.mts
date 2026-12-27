/** Evaluate the original curve sampler and material templates, no browser required. */
import {THREE,request} from "./three.mjs";
import {Face,FACE,SIDE,TURNED} from "./face.mts";
import {paint,BEND} from "./paint.mts";
import {CHEEK,FACE_FINISH,OUTLINE,LIGHT,COAT,TORSO,LEGS} from "./toon.mts";
const {closed=0,mood=0,views,bands} = request();
if (views) {
    const curves = views.map(([x,y,z]) => {
        const head=new THREE.Object3D(), eye=new THREE.Object3D();
        const face=new Face(head,head);
        eye.position.set(x,y,z);
        face.mood=mood;
        face.update(eye,0);
        face.close(closed);
        const {uCurve,uSlant,uBehind}=face.uniforms;
        return {side:SIDE.value,turned:TURNED.value,behind:uBehind.value,
            slant:uSlant.value.toArray(),curves:uCurve.value.map(p=>p.toArray())};
    });
    console.log(JSON.stringify(curves));
} else if (bands) console.log(JSON.stringify(paint(bands)));
else console.log(JSON.stringify({CHEEK,OUTLINE,LIGHT,face:FACE+FACE_FINISH,hair:paint(),BEND,
    coat:COAT,torso:TORSO,legs:LEGS}));
