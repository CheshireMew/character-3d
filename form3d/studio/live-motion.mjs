// Time is monotonic milliseconds. Use the interval between measurements,
// independently of the display clock. Speed is in channel units per second.
const alpha=(hz,seconds)=>1-1/(1+2*Math.PI*hz*seconds);
export class OneEuro{
  constructor(minHz,beta,derivativeHz=1.5,fastBeta=beta){
    this.minHz=minHz;this.beta=beta;this.fastBeta=fastBeta;this.derivativeHz=derivativeHz;
  }
  update(value,now,extraHz=0){
    const dt=(now-this.time)/1000;
    if(!(dt>0&&dt<.26)){
      this.velocity=0;this.value=value;
    }else{
      const rate=(value-this.raw)/dt;
      this.velocity+=alpha(this.derivativeHz,dt)*(rate-this.velocity);
      // Recover some of the spring's response time during deliberate motion.
      // The extra gain ramps in around a 1 Hz rise in the original cutoff.
      const speed=Math.abs(this.velocity),rise=this.beta*speed;
      const beta=this.beta+(this.fastBeta-this.beta)*(1-1/(1+rise*rise));
      const hz=this.minHz+beta*speed+extraHz;
      this.value+=alpha(hz,dt)*(value-this.value);
    }
    this.time=now;this.raw=value;
    return this.value;
  }
}

// Analytic critically damped response for one render interval, with the last
// measured target held fixed. Rates are in inverse seconds. At halfRange
// the response is halfway between the steady and deliberate-motion rates.
export class DampedSpring{
  constructor(steady,fast=steady,halfRange=1,maxSpeed=Infinity){
    this.steady=steady;this.fast=fast;this.halfRange=halfRange;
    this.maxSpeed=maxSpeed;this.velocity=0;
  }
  step(error,ms,alignment=1){
    if(ms<=0)return 0;
    const dt=ms*.001,d=Math.abs(error),sign=Math.sign(error);
    const ratio=d/this.halfRange;
    const w=this.steady+(this.fast-this.steady)*(1-1/(1+ratio*ratio));
    // Retain only momentum towards the new target. v <= w*d keeps the
    // trajectory monotone even if the target stops or reverses suddenly.
    const v=Math.min(w*d,Math.max(0,sign*this.velocity*alignment));
    const decay=Math.exp(-w*dt),j=w*d-v;
    this.velocity=sign*Math.min(this.maxSpeed,(v+w*dt*j)*decay);
    const travel=d*(-Math.expm1(-w*dt))-j*dt*decay;
    return sign*Math.min(this.maxSpeed*dt,d,Math.max(0,travel));
  }
}

// Each detector owns one slot. Replacing a pending timestamp costs no pixel
// copies. A busy worker picks up the newest frame as soon as it finishes.
export class FrameSlot{
  constructor(hz,dispatch){
    this.interval=1000/hz;this.dispatch=dispatch;
    this.due=-Infinity;this.pending=null;this.busy=false;
  }
  offer(now){
    if(this.busy){this.pending=now;return}
    if(now<this.due-2)return;
    this.busy=true;
    this.due=Math.max(this.due,now-this.interval*.45)+this.interval;
    this.dispatch(now);
  }
  done(now){
    this.busy=false;
    const next=this.pending;
    this.pending=null;
    if(next!=null&&now-next<120)this.offer(next);
  }
}
