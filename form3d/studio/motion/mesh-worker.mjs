// Register the message handler synchronously. The kernel awaits its Wasm
// fetch, so a static import can lose the one-time topology message.
const kernel=import('./mesh-kernel.mjs');
let solver,ready,initialized;
async function initialize({nodes,pairs,settings,backend}){
  const {allocate,ContactSolver}=await kernel;
  solver=Object.assign(new ContactSolver(),{nodes,pairs,settings,mode:'correct',backend},allocate(nodes));
  for(const n of nodes)n.rest=null;
  ready=prepare(solver);
}
// Build immutable traversal buffers while the player loads its first clip.
// No pose is submitted here. Only requested frames may advance solver history.
async function prepare(s){
  if(!s.useGPU(s.backend))return;
  try{s.gpu=await (await import('./mesh-gpu.mjs')).prepareGPU(s)}
  catch(e){s.gpuFailure=String(e.message||e)}
}
self.onmessage=async ({data})=>{
  try{
    if(data.nodes){
      initialized=initialize(data);
      await initialized;
      return
    }
    if(!initialized)throw Error('接触预览缺少初始网格');
    await initialized;
    const {pose,output,time,epoch,shift}=data;
    // A cold WebGPU pipeline may be queued behind first-frame shaders.
    // Auto can run the same exact tests on CPU until the broad phase is
    // available. Explicit GPU requests still wait for initialization.
    if(ready&&solver.backend==='gpu'){await ready;ready=null}
    const backend=solver.gpu||solver.backend==='gpu'?solver.backend:'cpu';
    solver.positions.set(pose);
    const report=await solver.solveAsync({time,clip:epoch},backend);
    report.backend=solver.lastBackend;
    output.set(solver.delta);
    self.postMessage({pose,output,time,epoch,shift,report},[pose.buffer,output.buffer])
  }catch(e){
    self.postMessage({error:String(e.stack||e)})
  }
};
