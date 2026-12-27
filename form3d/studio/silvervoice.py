"""Registered Silver Wolf narration through the public MediaFlow Pro CLI."""
from pathlib import Path
import json,os,re,subprocess,sys
from uuid import uuid4
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
ROOT=Path(os.environ.get('NYXIE_MEDIA_HOME',Path(__file__).resolve().parents[3]/'visual-multimedia'))
VOICE='game.honkai-star-rail.silverwolf.default'
RATE=48000

def require(ok,msg):
    if not ok:raise ValueError(msg)
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def invoke(script,*args,request=None):
    cp=subprocess.run(['node','scripts/'+script+'.mjs',*map(str,args)],cwd=ROOT,encoding='utf-8',
              input=json.dumps(request,ensure_ascii=False) if request is not None else None,
              stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if cp.returncode:raise RuntimeError((cp.stderr or cp.stdout)[-750:])
    return json.loads(cp.stdout)
def public(*args,**kw):
    return invoke('local-media-environment',*args,**kw)
def execute(operation,args,folder=None):
    req={'project':None,'operation':operation,'client_id':'visual-multimedia',
         'actor':{'kind':'agent','id':'visual-multimedia','name':'Visual Multimedia'},'arguments':args}
    if folder:(folder/'request.json').write_text(json.dumps(req,ensure_ascii=False,indent=2),encoding='utf-8')
    out=public('mediaflow','execute','--request','-',request=req)
    if folder:(folder/'result.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    require(out.get('ok'),str(out.get('error','语音引擎不可用')))
    return out['result']['result']
def check_voice():
    desc=public('mediaflow','describe','--summary')['result']
    require(desc['product']=='MediaFlow Pro' and 'speech.synthesize' in json.dumps(desc),'MediaFlow Pro 未提供语音合成')
    contract=public('mediaflow','describe','--operation','speech.synthesize')['result']['operation']
    require('speed_factor' in contract['arguments_schema']['properties'],'语音接口已变更')
    ready=execute('runtime.inspect',{})['capabilities']
    require(any(c['id']=='gpt-sovits-v2pro' and c['status']=='ready' for c in ready),'银狼语音引擎未就绪')
    ref=public('voice-resolve','--voice',VOICE)
    require(ref['id']==VOICE and ref['validation']['manual_voice_review']=='passed','未找到已审核的银狼音色')
    return ref

def synthesize(text,ref,seed,speed=1.25):
    task='nyxie-voice-'+uuid4().hex[:14]
    folder=Path(invoke('media-task-workspace','ensure','--task-id',task,'--expected-bytes',64000000)['path'])
    status='failed'
    try:
        args=dict(text=text,text_language='zh',speed_factor=speed,seed=seed,output_path=str(folder/'silverwolf.wav'))
        args.update({k:ref[k] for k in ('reference_audio','reference_text','reference_language')})
        (folder/'speech.txt').write_text(text,encoding='utf-8')
        reply=execute('speech.synthesize',args,folder)
        require(reply['reference_audio_sha256']==ref['reference_audio_sha256'] and reply['duration_seconds']>0,'银狼音色或输出不符')
        invoke('import-media-asset','--project',folder,'--id','nyxie-silverwolf',
          '--media-type','audio','--method','generated-in-project','--rights-status','confirmed',
          '--license','用户指定本机已审核的银狼参考声音，用于夜希口播','--usage','口播与发音对齐',
          '--provider','MediaFlow Pro','--generation-model',reply['engine']+':'+reply['engine_version'],
          '--generation-seed',seed,'--input',reply['output_path'],'--voice-id',VOICE,
          '--voice-name',ref['display_name'],'--language','zh','--speech-text',folder/'speech.txt',
          '--exact-voice','--capture',folder/'result.json')
        status='completed'
        return task
    finally:
        invoke('media-task-workspace','finalize','--task-id',task,'--status',status)

def sentences(clip,lines):
    # Measure real quiet runs before assigning sentence windows. Punctuation
    # only selects which observed breath separates adjacent sentences.
    tick=RATE//100
    frames=np.pad(np.abs(clip),(0,(-len(clip))%tick)).reshape(-1,tick).max(axis=1)
    active=np.flatnonzero(frames>max(.003,min(.013,np.percentile(frames,90)*.09)))
    require(len(active)>0,'合成配音为空')
    gaps=np.diff(active)
    counts=[len(re.findall('[\u3400-\u9fff]+',l['text'])) for l in lines]
    splits=np.flatnonzero(gaps>=22)
    lengths=[len(re.findall('[\u3400-\u9fff]',l['text'])) for l in lines]
    if len(splits)+1==sum(counts):
        splits=splits[np.cumsum(counts)[:-1]-1]
    elif len(splits)!=len(lines)-1:
        # Use voiced time, preferring a nearby measured valley. Do not
        # assign phonemes by proportional duration. Those use the ASR model.
        candidates=np.flatnonzero(gaps>=5)
        require(len(candidates)>=len(lines)-1,'停顿不足，无法可靠自动分句，请检查录音或缩短段落')
        breaks=[];j=0
        for i,d in enumerate(np.cumsum(lengths)[:-1]):
            choices=candidates[j:len(candidates)-(len(lines)-2-i)]
            target=len(active)*d/sum(lengths)
            score=np.abs(choices-target)/11-np.clip(gaps[choices]/10,0,4)
            best=int(np.argmin(score));breaks.append(choices[best]);j+=best+1
        splits=np.asarray(breaks,dtype=int)
    first=np.r_[active[0],active[splits+1]]
    last=np.r_[active[splits],active[-1]]
    windows=[(max(0,(a-3)*tick),min(len(clip),(b+5)*tick)) for a,b in zip(first,last)]
    return windows,frames

def assemble(lines,work,seed,existing=None):
    blocks=[]
    for l in lines:
        if not blocks or sum(len(q['text']) for q in blocks[-1])+len(l['text'])>380:blocks.append([])
        blocks[-1].append(l)
    ref=None if existing else check_voice()
    tasks=[existing] if isinstance(existing,str) else existing
    require(not tasks or len(tasks)==len(blocks),'录音段数不符')
    seq=[np.zeros(round(.24*RATE))]
    ledger=[]
    for i,group in enumerate(blocks):
        text='\n'.join(l['text'] for l in group)
        task=tasks[i] if tasks else synthesize(text,ref,seed+i)
        require(re.fullmatch(r'[a-zA-Z0-9_-]+',task),'请检查语音任务编号')
        folder=ROOT/'artifacts'/task
        job=read(folder/'request.json')['arguments']
        receipt=read(folder/'result.json')['result']['result']
        file=next(s for s in read(folder/'media-sources.json')['sources'] if s['id']=='nyxie-silverwolf')
        require(job['text']==text and job['speed_factor']==1.25 and file['speech']['provider_voice_id']==VOICE
                and file['integrity']['sha256']==receipt['output_sha256'],'请检查原始声音、台词与录音版本')
        sr,arr=wavfile.read(folder/file['file'])
        clip=arr.astype('float64')
        if arr.dtype.kind in 'iu':clip/=max(abs(np.iinfo(arr.dtype).min),1)
        if clip.ndim==2:clip=clip.mean(axis=1)
        clip=resample_poly(clip,RATE,sr)
        windows,_=sentences(clip,group)
        origin=sum(len(s) for s in seq)
        for line,(a,b) in zip(group,windows):
            line['start']=round((origin+a)/RATE,5);line['end']=round((origin+b)/RATE,5)
        seq.append(clip)
        if i+1<len(blocks):seq.append(np.zeros(max(0,round(.43*RATE)-(len(clip)-windows[-1][1]))))
        ledger.append(dict(task=task,id=file['id'],offset=origin/RATE))
    src=work/'spoken.wav'
    wavfile.write(src,RATE,np.concatenate(seq).astype('<f4'))
    return src,sum(map(len,seq))/RATE,dict(id=VOICE,name='银狼',speed_factor=1.25,sources=ledger)

def assemble_cuts(lines,edits,work,seconds,ffmpeg):
    """Conform independent Silver Wolf dialogue takes to picture, before ASR."""
    from functools import lru_cache
    @lru_cache(None)
    def take(task):
        require(re.fullmatch(r'nyxie-voice-[a-f0-9]+',task),'语音任务编号不正确')
        folder=ROOT/'artifacts'/task
        req=read(folder/'request.json')
        job=req['arguments']
        require(req['operation']=='speech.synthesize' and Path(job['output_path']).resolve()==(folder/'silverwolf.wav').resolve(),'录音来源不匹配')
        sr,arr=wavfile.read(folder/'silverwolf.wav')
        x=arr.astype(float)
        if arr.dtype.kind in 'iu':x/=max(abs(np.iinfo(arr.dtype).min),1)
        if x.ndim>1:x=x.mean(1)
        return resample_poly(x,RATE,sr),job
    require(len(edits)==len(lines),'配音片段数量与台词不符')
    track=np.zeros(round(seconds*RATE))
    end=0
    ref=public('voice-resolve','--voice',VOICE)
    ledger=[]
    for line,edit in zip(lines,edits):
        task=edit['task']
        audio,job=take(task)
        require(Path(ref['reference_audio']).resolve()==Path(job['reference_audio']).resolve()
              and ref['reference_text']==job['reference_text'],'素材使用了其他音色')
        start=round(edit['at']*RATE)
        a,b=map(lambda x:round(x*RATE),edit['cut'])
        require(0<=a<b<=len(audio) and start>=end,'录音切点越界或与前句重叠')
        part=audio[a:b].copy()
        speed=edit.get('tempo',1)
        require(.5<=speed<=1.6,'调整速度超出范围')
        if speed!=1:
            raw=subprocess.check_output([ffmpeg,'-nostdin','-v','error','-f','f32le','-ar',str(RATE),'-ac','1',
               '-i','pipe:0','-af','atempo='+str(speed),'-f','f32le','pipe:1'],input=part.astype('<f4').tobytes())
            part=np.frombuffer(raw,'<f4').astype(float)
        edge=min(len(part)//3,round(RATE*.009))
        part[:edge]*=np.linspace(0,1,edge);part[-edge:]*=np.linspace(1,0,edge)
        end=start+len(part)
        require(end<=len(track),'配音超出画面')
        track[start:end]=part
        line.update(start=start/RATE,end=end/RATE)
        ledger.append(dict(**edit,duration=len(part)/RATE,speed_factor=job['speed_factor']))
    path=work/'silver-edit.wav'
    wavfile.write(path,RATE,track.astype('<f4'))
    return path,seconds,dict(id=VOICE,name='银狼',sources=ledger)

