"""Local text / timed voice -> a reusable Nyxie performance. No Blender step."""
import sys, re, json, os, argparse, datetime, math, subprocess
from pathlib import Path
from uuid import uuid4
sys.dont_write_bytecode=True
CODE=Path(__file__).resolve().parent
selection=json.loads(os.environ['FORM3D_SELECTION'])
HOME=Path(selection['home'])
SOURCE=Path(selection['voice'])
REFERENCE=Path(selection['files']['reference.wav']['path'])
PROJECTS=HOME/'projects'
WORK=Path(os.environ['TEMP'])
import alignment as v
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
FPS=24
rate=48000
def check(ok,message):
    if not ok:raise ValueError(message)

def timed_recording(source,spec):
    """Consume a pre-recorded, aligned narration without starting a second TTS session."""
    if 'master' not in spec or 'cues' not in spec or 'take' in spec or 'lines' in spec:
        return spec
    check(isinstance(spec['master'],str) and Path(spec['master']).name=='master.wav',
          '连读时间表须与 master.wav 放在一起')
    check(source.with_name('master.wav').is_file(),'找不到时间表同目录的 master.wav')
    cues=spec['cues']
    check(isinstance(cues,list) and cues and all(isinstance(c,list) and len(c)==3 and
          type(c[0]) in (int,float) and type(c[1]) in (int,float) and isinstance(c[2],str) for c in cues),
          '分句应为开始秒、结束秒和实际读法')
    return dict(name=spec.get('name'), take='master.wav', voice='original',
                lines=[dict(start=a,end=b,text=text) for a,b,text in cues])
def split(text):
    # Keep punctuation and split longer dialogue at natural pauses.
    chunks=[]
    for phrase in re.split(r'(?<=[。！？!?；])|\n',text):
        phrase=phrase.strip()
        while len(phrase)>27:
            comma=max(phrase.rfind(s,7,26) for s in '，、：, ')
            n=comma+1 if comma>=0 else 22
            chunks.append(phrase[:n])
            phrase=phrase[n:]
        if phrase:chunks.append(phrase)
    return [dict(text=c) for c in chunks if re.search('[\u3400-\u9fff]',c)]
def direct(ln,i,total):
    s=ln['text']
    if re.search('再见|拜拜|谢谢|下次见|晚安|回头见',s):code='thanks'
    elif re.search('你好|嗨|欢迎|打招呼|大家好',s):code='hello'
    elif re.search('魔法|想一想|猜|为什么|怎么|思考|想想',s):code='think'
    elif re.search('肉垫|爪|喵|猫咪',s):code='paw'
    elif re.search('两种|比较|相比|区别|哪个|还是|一边',s):code='compare'
    elif re.search('重点|注意|首先|第一|记住',s):code='one'
    elif re.search('哈哈|好笑|逗你|笑',s):code='laugh'
    elif re.search('对吗|难道|真的|？|[?]',s):code='doubt'
    elif re.search('秘密|悄悄|听听',s):code='listen'
    else:code=('explain','idle','one','explain','compare')[i%5]
    code=ln.get('code',code)
    view={'think':'close','doubt':'close','compare':'waist','thanks':'full','explain':'waist','left':'waist','right':'waist','pivot':'full','turn':'full','walk':'full'}.get(code,'host')
    accent={'Smile':.12,'Joy_R':.08,'Joy_L':.08}
    if code in ('think','doubt'):accent={'Brow_L':.20,'Arch_R':.17,'Smirk':.18}
    elif code in ('explain','compare','one'):accent={'Brow_R':.18,'Smile':.08,'Wide_L':.08}
    elif code in ('paw','hello','laugh'):accent={'Joy_L':.13,'Joy_R':.1,'Smile':.18,'Smirk':.09}
    n=len(re.findall('[\u3400-\u9fff]',s))
    ln.setdefault('accents',[[max(1,round(n*.43)),.18,accent],[n,.17,{'Smile':.08,'Arch_L':.08}]])
    return code,dict(view=ln.get('view',view),anchor=ln.get('anchor',.5),yaw=ln.get('yaw',(-4 if i%2 else 3) if total>1 else 0),push=ln.get('push',.025 if i%2==0 else 0))

def narrate(lines,work,seed):
    src=Path(os.environ.get('NYXIE_TTS_HOME',CODE.parents[3]/'GPT-SoVITS-v2pro-20250604'))
    exe=src/'runtime/python.exe'
    check(exe.exists(),'找不到本机 GPT-SoVITS，也可以传入带时间的配音和台词')
    job=work/'lines.json'
    v.save(job,dict(lines=[o['text'] for o in lines],seed=seed,reference=str(REFERENCE)))
    env=dict(os.environ,HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',
             TEMP=str(work),TMP=str(work),HF_HOME=str(WORK/'hf'),TORCH_HOME=str(WORK/'torch'),
             NUMBA_CACHE_DIR=str(WORK/'numba'),PATH=str(src/'runtime')+os.pathsep+os.environ['PATH'])
    code=subprocess.run([str(exe),'-B','-X','utf8',str(CODE/'speech.py'),str(job)],cwd=src,env=env)
    check(code.returncode==0,'语音生成未完成，请检查本机模型配置')
def paste(lines,work):
    seq=[np.zeros(round(.27*rate))]
    for i,ln in enumerate(lines):
        sr,arr=wavfile.read(work/f'line-{i:03}.wav')
        raw=arr.astype(float)
        if raw.ndim==2:raw=raw.mean(1)
        if arr.dtype.kind in 'iu':raw=raw/np.iinfo(arr.dtype).max
        x=resample_poly(raw,rate,sr)
        edges=np.flatnonzero(np.abs(x)>max(.001,np.max(np.abs(x))*.012))
        check(len(edges)>1,f'第 {i+1} 句没有声音')
        x=x[max(0,edges[0]-2304):edges[-1]+3840]
        x[:320]*=np.linspace(0,1,320)
        x[-480:]*=np.linspace(1,0,480)
        ln['start']=round(sum(map(len,seq))/rate,5)
        ln['end']=round(ln['start']+len(x)/rate,5)
        seq.extend([x,np.zeros(round(rate*(.38 if i+1==len(lines) else .34)))])
    arr=np.concatenate(seq)
    wavfile.write(work/'spoken.wav',rate,arr.astype('<f4'))
    return work/'spoken.wav',math.ceil(len(arr)*FPS/rate)/FPS

def build(source,work,prepared=False,voice=None,task=None,title=None):
    sys.path.insert(0,str(CODE.parents[1]))
    from form3d.studio.clearance import require_motion
    from form3d.studio.publication import PerformanceFiles
    require_motion(selection)
    if source.suffix.lower()=='.json':spec=timed_recording(source,v.read(source))
    else:spec=dict(text=source.read_text(encoding='utf-8-sig'),name=source.stem)
    label=title or spec.get('name') or 'Nyxie-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    check(re.fullmatch(r'[\w-]{1,72}',label) and label.casefold()!=REFERENCE.stem.casefold(),'请避开参考表演名，用中文、字母、数字或短横线命名新表演')
    lines=spec.get('lines') or split(spec.get('text',''))
    check(lines,'请填写中文台词')
    for ln in lines:
        check(isinstance(ln,dict) and re.search('[\u3400-\u9fff]',ln['text']) and not re.search('[a-zA-Z0-9]',ln['text']),'台词请用中文，数字和拼音写成中文读法')
        if 'emotion' in ln:
            check(ln['emotion'] in ('calm','curious','ponder','sly','bright','startled','secret','warm','concern','sad','serious','cross','frightened','relieved','defiant'),'请检查情绪名称')
        if 'emphasis' in ln:
            check(type(ln['emphasis']) is int and 1<=ln['emphasis']<=len(re.findall('[\u3400-\u9fff]',ln['text'])),'重读字序号从 1 开始，只数汉字')
    base=PROJECTS
    base.mkdir(exist_ok=True)
    files = PerformanceFiles(base, SOURCE, label)
    files.check_available()
    bank=set(v.read(Path(selection['files']['expressions.json']['path']))['clips'])
    bank.update(m['code'] for m in v.read(Path(selection['files']['gestures11.json']['path']))['clips'])
    bank.update(('scanstep','lowlook','spring','recoil','recover','retort'))
    acts=[]
    for i,ln in enumerate(lines):
        code,shot=direct(ln,i,len(lines))
        check(code in bank and shot['view'] in ('host','waist','full','close'),'检查动作和机位')
        acts.append((code,shot))
    voice=voice or spec.get('voice','silverwolf')
    check(voice in ('silverwolf','original'),'声音请选 silverwolf 或 original')
    info=None
    if spec.get('voiceCuts'):
        from silvervoice import assemble_cuts
        check(voice=='silverwolf','剪辑的声音必须匹配银狼录音')
        src,duration,info=assemble_cuts(lines,spec['voiceCuts'],work,float(spec['duration']),v.tools['ffmpeg'])
    elif spec.get('take'):
        src=(source.parent/spec['take']).resolve()
        check(src.is_file(),'找不到配音')
        duration=float(spec.get('duration',subprocess.check_output([v.tools['ffprobe'],'-v','error','-show_entries','format=duration','-of','default=nk=1:nw=1',str(src)])))
        duration=math.ceil(duration*FPS-1e-5)/FPS
    elif voice=='silverwolf' and not prepared:
        from silvervoice import assemble
        src,seconds,info=assemble(lines,work,int(spec.get('seed',215)),task)
        duration=math.ceil(seconds*FPS-1e-5)/FPS
    else:
        if prepared:
            check(v.read(work/'lines.json')['lines']==[ln['text'] for ln in lines],'合成缓存台词不一致')
        else:narrate(lines,work,int(spec.get('seed',215)))
        src,duration=paste(lines,work)
    prev=0
    starts=[1]
    for i,ln in enumerate(lines):
        check(prev<=ln.get('start',-1)<ln.get('end',-1)<=duration,'每句需要有效的 start、end 秒数，不能重叠')
        if i:
            at=1+round(float(ln.get('actionAt',.5*(prev+ln['start'])))*FPS)
            check(starts[-1]<at<=round(duration*FPS),'检查动作时间线顺序')
            starts.append(at)
        prev=ln['end']
    moves=[];shots=[]
    for at,(code,shot) in zip(starts,acts):
        moves.append(dict(at=at,code=code));shots.append(dict(at=at,**shot))
    plan=dict(name=label,action='sequence',moves=moves,shots=shots,size=[1920,1080],background=spec.get('background','#FFFFFF'))
    settings=dict(name=label,lines=lines,fps=FPS,duration=duration)
    x=v.audio(src,work/'normalized.wav',duration,lines)
    parts=[]
    for at in range(0,len(x),240000):
        lo=max(0,at-16000);start=(at-lo)//320
        parts.append(v.infer(x[lo:at+256000])[start:start+750])
    post=np.concatenate(parts)
    vocab=v.read(v.MODEL/'vocab.json')
    labels=sorted(vocab,key=vocab.get)
    beats=[v.align(ln,x,post,labels) for ln in lines]
    perf=v.performance(settings,x,beats)
    perf.update(name=label,template=plan,script=lines)
    if info:perf['narration']=info
    check(len(perf['mouth']['Jaw_Open'])==round(duration*FPS),'表情与声音帧数不一致')
    srt=[]
    for i,(ln,words) in enumerate(zip(lines,beats),1):
        start=max(0,words[0]['on']-.08)
        end=min(duration,words[-1]['off']+.19,beats[i][0]['on']-.12 if i<len(beats) else duration)
        srt.append(f"{i}\n{v.substamp(start)} --> {v.substamp(end)}\n{ln['text']}\n")
    require_motion(selection)
    files.publish(work/'normalized.wav', '\n'.join(srt), perf)
    # The realtime director selects gestures from actual prosody. Report the
    # same plan the studio will use instead of V09's preliminary shot labels.
    try:
        output=subprocess.check_output(['node',str(CODE/'export.mjs'),'--id',label,'--plan'],cwd=HOME)
        chosen=json.loads(output)['moves']
    except (OSError,subprocess.SubprocessError,ValueError,KeyError):
        chosen=None
    print(json.dumps(dict(id=label,seconds=duration,moves=chosen),ensure_ascii=False))
if __name__=='__main__':
    args=argparse.ArgumentParser(description='台词或带时间的配音转为实时表演')
    args.add_argument('script',type=Path)
    args.add_argument('--prepared',type=Path,help='复用已合成且文本一致的分句')
    args.add_argument('--voice',choices=['silverwolf','original'])
    args.add_argument('--voice-task',help='复用同一文本的银狼语音任务')
    args.add_argument('--name',help='指定新片名')
    config=args.parse_args()
    work=config.prepared or WORK/('speech-'+uuid4().hex[:10])
    work.mkdir(exist_ok=True,parents=True)
    build(config.script.resolve(),work.resolve(),bool(config.prepared),config.voice,config.voice_task,config.name)

