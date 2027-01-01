import {observe} from './face-input.mjs';

let face;
async function start(){
  const {FilesetResolver,FaceLandmarker}=await import('/face-assets/vision_bundle.mjs');
  const files=await FilesetResolver.forVisionTasks('/face-assets/wasm',true);
  face=await FaceLandmarker.createFromOptions(files,{
    baseOptions:{modelAssetPath:'/face-assets/face_landmarker.task',delegate:'CPU'},
    runningMode:'VIDEO',numFaces:1,outputFaceBlendshapes:true,outputFacialTransformationMatrixes:true
  });
  self.postMessage({ready:true});
}
self.onmessage=({data:{image,time}})=>{
  try{
    const result=face.detectForVideo(image,time);
    const aspect=image.width/image.height,points=result.faceLandmarks?.[0];
    // A temporary image scale for cropped shoulders. Never added to the
    // recorded face channels or to the expression calibration samples.
    const a=points?.[33],b=points?.[263];
    const anchor=a&&b?{x:(a.x+b.x)/2,y:(a.y+b.y)/2,z:0,
      span:Math.hypot((a.x-b.x)*aspect,a.y-b.y)*3.6}:null;
    self.postMessage({observation:observe(result,aspect),anchor,time});
  }catch(e){self.postMessage({error:e.message||String(e)})}
  finally{image.close()}
};
start().catch(e=>self.postMessage({error:'面捕组件无法载入，请检查 local.json 的 faceCapture 配置。'+e.message}));
