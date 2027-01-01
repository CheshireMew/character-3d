  // WebGL backbuffer is bottom first and premultiplied. Return straight RGBA, ffmpeg does the flip.
  export function readPixels(stage,out){
    const gl=stage.gl;
    gl.readPixels(0,0,stage.width,stage.height,gl.RGBA,gl.UNSIGNED_BYTE,out);
    const err=gl.getError();if(err!==gl.NO_ERROR)throw Error('WebGL 读出失败 '+err);
    if(gl.getContextAttributes().premultipliedAlpha){
      for(let j=3;j<out.length;j+=4){
        const a=out[j];if(a===255||a===0)continue;
        const m=255/a;
        out[j-3]=Math.min(255,out[j-3]*m+.5);
        out[j-2]=Math.min(255,out[j-2]*m+.5);
        out[j-1]=Math.min(255,out[j-1]*m+.5)
      }
    }
    return out
  }
