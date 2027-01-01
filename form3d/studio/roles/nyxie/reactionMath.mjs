import * as T from 'three';
export const V=T.Vector3,Q=T.Quaternion,M=T.Matrix4,R=Math.PI/180;
export const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
export const rot=(pitch=0,yaw=0,roll=0)=>new Q().setFromEuler(new T.Euler(R*pitch,R*yaw,R*roll,'YXZ'));
export const unit=new Q(),v=(x=0,y=0,z=0)=>new V(x,y,z);
