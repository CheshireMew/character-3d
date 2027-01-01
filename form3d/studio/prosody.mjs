// The project stores normalized 48 kHz PCM alongside syllable timing. Analyse the
// recording once, not the playback volume (which can change while scrubbing).
const clip=(x,a=-1,b=1)=>Math.min(b,Math.max(a,x));
const round=x=>Math.round(x*1000)/1000;
function quantile(arr,p,otherwise=0){
  if(!arr.length)return otherwise;
  const s=arr.slice().sort((a,b)=>a-b);
  const u=p*(s.length-1),i=Math.floor(u);
  return s[i]+(s[Math.min(i+1,s.length-1)]-s[i])*(u-i)
}

function mono(buffer){
  const d=new DataView(buffer.buffer,buffer.byteOffset,buffer.byteLength);
  const tag=i=>String.fromCharCode(...buffer.subarray(i,i+4));
  if(tag(0)!=='RIFF'||tag(8)!=='WAVE')throw Error('语气分析需要 WAV 配音');
  let chans,hz,byte,start,end,fmt;
  for(let i=12;i+8<=d.byteLength;){
    const size=d.getUint32(i+4,true),p=i+8;
    if(tag(i)==='fmt '){
      fmt=d.getUint16(p,true);chans=d.getUint16(p+2,true);
      hz=d.getUint32(p+4,true);byte=d.getUint16(p+14,true)/8;
      if(fmt===65534)fmt=d.getUint16(p+24,true);
    }else if(tag(i)==='data'){start=p;end=Math.min(d.byteLength,p+size);break}
    i=p+size+(size&1)
  }
  if(!start||!chans||!hz||!((fmt===1&&[2,3,4].includes(byte))||(fmt===3&&byte===4)))throw Error('请用 Compose.cmd 规范化配音格式');
  const out=new Float32Array(Math.floor((end-start)/(chans*byte)*8000/hz));
  const stride=byte*chans;
  for(let i=0;i<out.length;i++){
    const from=Math.floor(i*hz/8000),to=Math.max(from+1,Math.floor((i+1)*hz/8000));
    let sum=0;
    for(let off=start+from*stride;off<start+to*stride;off+=byte){
      if(fmt===3)sum+=d.getFloat32(off,true);
      else if(byte===2)sum+=d.getInt16(off,true)/32768;
      else if(byte===3)sum+=(d.getInt16(off+1,true)*256+d.getUint8(off))/8388608;
      else sum+=d.getInt32(off,true)/2147483648
    }
    out[i]=sum/((to-from)*chans)
  }
  return out
}

// YIN cumulative mean normalized difference. Reject noise and breath rather
// than turning unvoiced consonants or a whispered 哦 into a pitch leap.
const maxLag=108,win=192;
function fundamental(x,i,diff){
  if(i<0||i+win+maxLag>=x.length)return 0;
  let running=0,best=0;
  for(let lag=1;lag<=maxLag;lag++){
    let sum=0;
    for(let j=i;j<i+win;j++){const a=x[j]-x[j+lag];sum+=a*a}
    running+=sum;
    diff[lag]=sum*lag/(running+1e-12);
    if(lag>14){
      if(!best||diff[lag]<diff[best])best=lag;
      if(diff[lag-1]<.145&&diff[lag]>diff[lag-1]){best=lag-1;break}
    }
  }
  if(!best||best>=maxLag||diff[best]>.245)return 0;
  const a=diff[best-1],b=diff[best],c=diff[best+1];
  return 8000/(best+clip((a-c)/(2*(a+c-2*b)+1e-8),-.5,.5))
}
export function analyseVoice(buffer,timing){
  const x=mono(buffer),envelope=[],diff=new Float32Array(maxLag+1);
  for(let i=0;i<x.length;i+=80){
    let level=0;
    for(let j=Math.max(0,i-96);j<Math.min(x.length,i+96);j++)level+=x[j]*x[j];
    envelope.push(10*Math.log10(1e-10+level/192))
  }
  const floor=Math.max(-56,quantile(envelope,.92)-26);
  const f0=envelope.map((db,i)=>db<floor?0:fundamental(x,i*80-119,diff));
  const center=quantile(f0.filter(Boolean),.5,0);
  const pitch=f0.map(f=>f&&center?12*Math.log2(f/center):null);
  const levels=envelope.filter(x=>x>=floor);
  const ref=quantile(levels,.66,-25),range=Math.max(5,quantile(levels,.93)-ref);
  function word(beat,prev,next){
    const a=Math.max(0,Math.round(100*Math.max(beat.on-.015,prev?(prev.t+beat.t)/2:0)));
    const b=Math.min(envelope.length,Math.round(100*Math.min(beat.off+.02,next?(next.t+beat.t)/2:Infinity)));
    const dbs=envelope.slice(a,b),top=quantile(dbs,.82,-90);
    const notes=pitch.slice(a,b).filter((v,i)=>v!=null&&Math.abs(v)<10.5&&dbs[i]>=top-13);
    const toned=notes.length>=3,q=Math.max(1,Math.round(notes.length*.35));
    const h=toned?quantile(notes,.5):0;
    const lift=toned?quantile(notes.slice(-q),.5)-quantile(notes.slice(0,q),.5):0;
    // A pause may sit inside an extended alignment interval. Require a run of
    // quiet windows; do not interpret a single unvoiced onset as a rest.
    let gap=0,run=0,release=Math.round(beat.off*100);
    if(next)for(let i=Math.round(beat.t*100);i<=Math.round(next.t*100);i++){
      run=envelope[i]<floor?run+1:0;
      if(run>gap){gap=run;release=i+1}
    }
    const silence=next?Math.max(0,next.on-beat.off,gap>=9?gap/100:0):0;
    const weight=dbs.map(db=>10**((db-top)/10)).reduce((p,e,i)=>[p[0]+e,p[1]+e*i],[0,0]);
    const at=a+weight[1]/(weight[0]||1);
    return {at:round(.42*beat.t+.58*at/100),db:round(top),power:round(clip((top-ref)/range)),
      voiced:toned,note:round(clip(h/5)),rise:round(clip(lift/5.5)),
      gap:round(silence),release:round(gap>=9?release/100:next?.on??beat.off)}
  }
  return {hz:Math.round(center),syllables:timing.map(row=>row.map((v,i)=>word(v,row[i-1],row[i+1])))}
}
