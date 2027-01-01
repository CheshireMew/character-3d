import assert from 'node:assert/strict';
import test from 'node:test';
import {between,transitionPair} from './continuity.mjs';
import {takes,portion} from './roles/nyxie/reactions14.mjs';

const bank={peaks:{},clips:{hello:{length:72},walk:{length:64}}};
for(const [code,take] of Object.entries(takes))bank.clips[code]={length:take.frames};
const route=(from,to)=>transitionPair(bank,from,to,24);

test('joined reaction takes meet on the same loaded posture in one direction only',()=>{
  const {moves,kind}=route('lowlook','spring');
  assert.equal(kind,'join');
  const edge=moves[0].end;
  const left=between(moves,0,edge-1).a,right=between(moves,1,edge).a;
  assert.deepEqual(portion(takes[left.code],left.body),{u:150,strength:1});
  assert.deepEqual(portion(takes[right.code],right.body),{u:150,strength:1});
  assert.equal(route('spring','lowlook').kind,'blend');
  assert.equal(route('walk','hello').kind,'cut');
  assert.throws(()=>route('walk','walk'));
  assert.throws(()=>route('hello','missing'))
});

test('the step is home throughout an independent crossfade, including subframes',()=>{
  for(const code of ['scanstep','lowlook','spring']){
    for(const [from,to] of [['hello',code],[code,'hello']]){
      const {moves,kind}=route(from,to);
      assert.equal(kind,'blend');
      const [a]=moves;
      const mid=a.end-.5;
      for(let i=1;i<32;i++){
        const offset=mid+a.out*(i/16-1);
        const {a:left,b:right,r}=between(moves,offset<a.end?0:1,offset);
        assert.ok(r>0&&r<1);
        assert.equal(left.code,from);
        assert.equal(right.code,to);
        const body=from===code?left.body:right.body;
        // scanstep starts at a real standing key with strength 1.
        const home=from===code?takes[code].frames-1:0;
        assert.equal(body,home)
      }
    }
  }
});
