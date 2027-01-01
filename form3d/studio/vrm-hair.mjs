// The offline writer and the interactive player use the same fit. One UTF-8
// header followed by packed arrays avoids rounding vertices in a text format.
import {fitHair} from './motion/hair-fit.mjs';
import {readFileSync} from 'node:fs';
const raw=readFileSync(0),nl=raw.indexOf(10);
const data=JSON.parse(raw.toString('utf8',0,nl));
let offset=nl+1;
for(const k of ['hair','face','eyes']){
  const length=data[k]*12;
  data[k]=new Float32Array(raw.buffer.slice(raw.byteOffset+offset,raw.byteOffset+offset+length));
  offset+=length
}
if(offset!==raw.length)throw Error('模型顶点数据不完整');
const {indices,weights,...plan}=fitHair(data);
process.stdout.write(JSON.stringify(plan)+'\n');
process.stdout.write(Buffer.from(indices.buffer));
process.stdout.write(Buffer.from(weights.buffer));
