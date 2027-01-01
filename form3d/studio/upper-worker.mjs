// Each task gets an isolated WASM module. Keep only the current frame.
const hands=new URL(self.location.href).searchParams.get('part')==='hands';
let model,last=-1;
async function start(){
 const {FilesetResolver,PoseLandmarker,HandLandmarker}=await import('/face-assets/vision_bundle.mjs');
 const files=await FilesetResolver.forVisionTasks('/face-assets/wasm',true);
 const Task=hands?HandLandmarker:PoseLandmarker;
 const modelAssetPath=hands?'/face-assets/hand_landmarker.task':'/face-assets/pose_landmarker_lite.task';
 const options=hands?{numHands:2,minHandDetectionConfidence:.43,minHandPresenceConfidence:.44}:
   {numPoses:1,minPoseDetectionConfidence:.45,minPosePresenceConfidence:.43,outputSegmentationMasks:false};
 for(const delegate of ['GPU','CPU']){
   try{
     model=await Task.createFromOptions(files,{baseOptions:{modelAssetPath,delegate},
       runningMode:'VIDEO',minTrackingConfidence:.48,...options});
     self.postMessage({ready:true,delegate});
     return;
   }catch(e){if(delegate==='CPU')throw e}
 }
}
self.onmessage=({data:{image,time}})=>{
 try{
   last=Math.max(last+1,Math.round(time));
   const result=model.detectForVideo(image,last);
   const aspect=image.width/image.height;
   if(hands)self.postMessage({time,aspect,palms:result.landmarks.map((points,i)=>({
     points,world:result.worldLandmarks[i],label:result.handedness[i]?.[0]?.categoryName
   }))});
   else self.postMessage({time,aspect,points:result.landmarks[0],world:result.worldLandmarks[0]});
 }catch(e){self.postMessage({error:e.message||String(e)})}
 finally{image.close()}
};
start().catch(e=>self.postMessage({error:e.message||String(e)}));
