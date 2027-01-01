// Each instance owns immutable binding data and a private WebAssembly heap.
let instance,input,output,parameters;
self.onmessage=({data})=>{
  try{
    if(data.kernel){
      const {kernel,bindings,args,inSlot,outSlot}=data;
      instance=new WebAssembly.Instance(kernel,{env:{sin:Math.sin}}).exports;
      for(const [slot,bytes] of bindings)
        new Uint8Array(instance.memory.buffer,instance.channel(slot),bytes.byteLength).set(bytes);
      input=instance.channel(inSlot);output=instance.channel(outSlot);parameters=args;
      self.postMessage({ready:true});return
    }
    const {packet,bytes}=data,start=performance.now();
    new Uint8Array(instance.memory.buffer,input,bytes).set(new Uint8Array(packet,0,bytes));
    if(instance.solve(...parameters)<0)throw Error('Invalid contact batch');
    new Uint8Array(packet,0,data.length).set(new Uint8Array(instance.memory.buffer,output,data.length));
    self.postMessage({packet,work:performance.now()-start},[packet])
  }catch(error){self.postMessage({error:String(error)})}
};
