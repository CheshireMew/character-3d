// Both the inspector and Three.js use this function in linear view space.
export const finishGLSL = `
uniform int f3dKind;
uniform vec3 f3dTint;
uniform vec3 f3dParams;
vec3 f3dFinish(vec3 lit, vec3 baseRGB, vec3 N) {
    float amount=f3dParams.x, width=f3dParams.y, level=f3dParams.z;
    float facing=clamp(abs(N.z),0.,1.);
    float edge=pow(1.-facing,3.);
    if(f3dKind==1) {
        // Soften small dark valleys without changing the actual face normals.
        return mix(lit,max(lit,baseRGB*f3dTint),amount*facing);
    }
    if(f3dKind==2) {
        float band=1.-smoothstep(width*.2,width,abs(N.y-level));
        return lit+amount*f3dTint*(band*facing*facing+.22*edge);
    }
    if(f3dKind==3) {
        float glint=1.-smoothstep(.0,width,abs(reflect(vec3(0.,0.,-1.),N).y-level));
        return lit+amount*f3dTint*(glint+.35*edge);
    }
    if(f3dKind==4) return lit+amount*f3dTint*sqrt(max(baseRGB,vec3(0.)))*edge;
    return lit;
}
`;

const patched=new WeakSet();
export function finishMaterial(m) {
    const f=m?.userData?.form3dFinish;
    if(!f||!m.isMeshStandardMaterial||patched.has(m))return;
    const kind=['','skin','hair','metal','cloth'].indexOf(f.kind);
    if(kind<1)return;
    const prior=m.onBeforeCompile, key=m.customProgramCacheKey();
    m.customProgramCacheKey=()=>key+'|form3d-finish-v1';
    m.onBeforeCompile=function(s,r) {
        prior.call(this,s,r);
        const anchor='#include <opaque_fragment>';
        if(!s.fragmentShader.includes(anchor))throw Error('Missing Three.js opaque_fragment');
        Object.assign(s.uniforms,{f3dKind:{value:kind},f3dTint:{value:f.color??[1,1,1]},
          f3dParams:{value:[f.strength??.25,f.width??.12,f.level??.42]}});
        s.fragmentShader=finishGLSL+s.fragmentShader.replace(anchor,
            'outgoingLight=f3dFinish(outgoingLight,diffuseColor.rgb,normal);\n'+anchor);
    };
    m.needsUpdate=true;
    patched.add(m);
}
