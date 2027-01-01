import {FrontSide} from 'three';

// Fit02's white crosses and binding are painted on the cape itself. The
// black facing has its own inward-wound triangles, joined along the hem.
// Drawing both sides of both layers lets the back of the facing obscure
// the paint as the two independently triangulated surfaces flex.
export function fitCapeTrim(actor){
  const {atelier}=actor.data,coat=actor.parts.Coat;
  if(atelier?.hair!=='HairFlow41'||atelier.fit!=='Fit02'||
     !coat?.geometry.hasAttribute('_nxfacing'))return ()=>{};
  const {material}=coat,{side,defines}=material;
  // The fitted coat no longer includes the blouse. Applying its old
  // chest clamp only below the collar cutoff folds the painted edge at
  // y=1.20 m. Keep the arm and hem fits without that depth clamp.
  material.defines={...defines,NX_FIT02_CAPE:1};
  // Keep the actual lining visible from inside, and use normal depth
  // testing against the bow, sleeves and hands in both outfit passes.
  material.side=FrontSide;
  material.needsUpdate=true;
  return ()=>{
    material.defines=defines;
    material.side=side;
    material.needsUpdate=true
  }
}
