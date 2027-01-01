// Only run on requested review frames. Names label a report, never identify
// a triangle pair: material splits can give multiple primitives the same name.
export function watchPairs(spec,pairs,resolve){
  if(spec===undefined)return [];
  if(!Array.isArray(spec)||!spec.length)throw Error('watch 需要非空检查列表');
  const names=new Set();
  return spec.map(q=>{
    const {id,parts,against,maxCrossings,maxInside,noRegression=false}=q??{};
    if(typeof id!=='string'||!id.trim()||names.has(id))throw Error('watch 需要唯一 id');
    if(Object.keys(q).some(k=>!['id','parts','against','maxCrossings','maxInside','noRegression'].includes(k)))
      throw Error('未知的 watch 检查项 '+id);
    names.add(id);
    if(typeof noRegression!=='boolean'||[maxCrossings,maxInside].some(x=>x!==undefined&&(!Number.isSafeInteger(x)||x<0)))
      throw Error('无效的检查上限 '+id);
    const select=values=>{
      if(!Array.isArray(values)||!values.length)throw Error('watch 需要 parts 和 against 数组 '+id);
      return new Set(values.map(v=>{
        const name=typeof v==='string'?v:v?.name;
        if(typeof v==='object'&&v&&Object.keys(v).some(k=>k!=='name'&&k!=='primitive'))
          throw Error('检查对象只支持 name、primitive '+id);
        const found=typeof name==='string'&&name?resolve(name,v.primitive):[];
        if(found.length!==1)throw Error('检查对象不存在或不唯一 '+id+' / '+name);
        return found[0]
      }))
    };
    const indices=[];
    const outer=select(parts),inner=select(against);
    for(const item of outer)for(const base of inner){
      const index=pairs.findIndex(r=>r.item===item&&r.base===base);
      if(index<0)throw Error('未启用该层间或自碰撞检查 '+id+' / '+item.name+' / '+base.name);
      indices.push(index)
    }
    return {id,indices,maxCrossings,maxInside,noRegression}
  })
}

const zero={crossings:0,inside:0};
const worse=(x,y)=>x.crossings>y.crossings||x.inside>y.inside;
const total=(rows,key)=>rows.reduce((a,r)=>({
  crossings:a.crossings+r[key].crossings,inside:a.inside+r[key].inside
}),zero);
const counts=(r,after)=>after?{inter:r.after-r.selfAfter,self:r.selfAfter,inside:r.insideAfter}:
  {inter:r.before-r.selfBefore,self:r.selfBefore,inside:r.insideBefore};

// Exact playback has a before/after pair. Sparse playback additionally has a
// bind-only control. Both paths evaluate the same enrolled pairs including zeros.
export function contactReview(c,sample){
  const live=c.report;
  if(!live||live.mode==='preview')return null;
  const sparse=live.solver==='realtime';
  const {raw,bound,final}=sparse?(sample??c.audit()):{raw:live,final:live};
  const index=r=>new Map(r?.details.map(d=>[d.pairIndex,d]));
  const a=index(raw),b=index(bound),f=index(final);
  const details=c.pairs.map(({item,base,self},pairIndex)=>{
    const before=a.get(pairIndex)?.before??zero,after=f.get(pairIndex)?.after??zero;
    const control=bound?(b.get(pairIndex)?.after??zero):before;
    return {pairIndex,part:item.name,against:base.name,self:!!self,before,...bound&&{bound:control},after,
      regressed:worse(after,control),worseThanRaw:worse(after,before)}
  });
  const watch=c.watch.map(({id,indices,maxCrossings,maxInside,noRegression})=>{
    const rows=indices.map(i=>details[i]);
    const after=total(rows,'after'),regressions=rows.filter(r=>r.regressed).length;
    const failed=after.crossings>maxCrossings||after.inside>maxInside||noRegression&&regressions>0;
    const insideChecked=indices.filter(i=>c.pairs[i].side===1&&c.pairs[i].base.closed).length;
    return {id,pairs:rows.length,insideChecked,raw:total(rows,'before'),...bound&&{bound:total(rows,'bound')},
      final:after,regressions,guarded:maxCrossings!==undefined||maxInside!==undefined||noRegression,failed}
  });
  const regressions=details.filter(d=>d.regressed||d.worseThanRaw);
  const summary={checked:final.checked,selfChecked:final.selfChecked,
    insideChecked:c.pairs.filter(r=>r.side===1&&r.base.closed).length,raw:counts(raw,false),
    ...bound&&{bound:counts(bound,true)},...live.refinement&&{refinement:live.refinement},
    final:counts(final,true),watch,regressions,
    failed:watch.some(w=>w.failed),needsReview:final.needsReview||!!regressions.length};
  const report={...final,mode:live.mode,before:raw.before,insideBefore:raw.insideBefore,selfBefore:raw.selfBefore,
    maxMM:live.maxMM,details,watch,...bound&&{bound:bound.after,insideBound:bound.insideAfter,selfBound:bound.selfAfter}};
  return {summary,report}
}

export function accumulateWatch(stats,m,code,frame){
  for(const k of ['selfBefore','selfAfter','bound','insideBound','selfBound'])
    if(m[k]!=null)stats[k]=(stats[k]??0)+m[k];
  if(m.selfChecked!=null)stats.selfChecked=m.selfChecked;
  if(m.details.some(r=>r.regressed||r.worseThanRaw))stats.regressionFrames=(stats.regressionFrames??0)+1;
  if(!m.watch?.length)return;
  stats.watch??=m.watch.map(({id,pairs})=>({id,pairs,failedFrames:0,regressionFrames:0}));
  m.watch.forEach((w,i)=>{
    const acc=stats.watch[i];
    if(w.failed){acc.failedFrames++;acc.firstFailure??={code,frame,...w}}
    if(w.regressions)acc.regressionFrames++;
    for(const step of ['raw','bound','final'])if(w[step]){
      acc[step]??={crossings:0,inside:0};
      for(const field of ['crossings','inside'])acc[step][field]+=w[step][field]
    }
  })
}
