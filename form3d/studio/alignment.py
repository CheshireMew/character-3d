"""Prepare a Mandarin performance against the current Nyxie camera timeline."""
from pathlib import Path
import os, sys, argparse, subprocess, json, re, math
import numpy as np
from scipy.signal import resample_poly, butter, sosfilt, find_peaks
from scipy.ndimage import gaussian_filter1d, uniform_filter1d, maximum_filter1d
from scipy.io import wavfile
import onnxruntime as rt
sys.path.append('D:/Tools/MediaFlow/.venv/Lib/site-packages')
from pypinyin import lazy_pinyin
from scipy.special import softmax
HERE=Path(__file__).resolve().parent
HOME=HERE.parents[1]
MODEL=Path(os.getenv('FORM3D_LIP_MODEL','D:/Tools/models/puppetloom-speech'))
tools=json.loads((HOME/'local.json').read_text(encoding='utf-8-sig'))
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def save(p,data): p.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf-8')

def audio(source,dest,seconds,lines):
    # Mono voice for centre playback and facial analysis. Match phrase loudness
    # with slow gain changes in the gaps, preserving consonant transients.
    rate=48000
    raw=subprocess.check_output([tools['ffmpeg'],'-v','error','-nostdin','-i',str(source),'-map','0:a:0','-vn','-f','f32le','-ac','1','-ar',str(rate),'-'])
    x=np.frombuffer(raw,'<f4').astype(float)
    n=round(seconds*rate)
    if len(x)>n+rate//10 and np.max(np.abs(x[n:]))>.003: raise ValueError('音轨超出镜头，请先调整台词或分镜')
    x=np.pad(x[:n],(0,max(0,n-len(x))))
    x=sosfilt(butter(2,75,fs=rate,btype='highpass',output='sos'),x)
    if max(abs(x))<1e-5: raise ValueError('音频为空')
    anchors=[0];gains=[]
    for line in lines:
        a,b=round(line['start']*rate),round(line['end']*rate)
        part=x[a:b]
        loud=np.sqrt(np.mean(part**2))
        if loud<.00005: raise ValueError('检查无声分句 '+line['text'])
        g=.091/loud
        gains.extend([g,g])
        anchors.extend([a,b])
    # Keep slight energy differences between a whisper and a greeting.
    g=np.median(gains)
    gains=np.clip(gains,g*.63,g*1.7)
    x*=np.interp(np.arange(n),anchors[1:],gains)
    x[:480]*=np.linspace(0,1,480)
    x[-960:]*=np.linspace(1,0,960)
    peak=maximum_filter1d(np.abs(x),size=962)
    reduction=np.minimum(1,.79/(peak+1e-8))
    x*=uniform_filter1d(reduction,size=700)
    wavfile.write(dest,rate,np.round(np.clip(x,-.94,.94)*32767).astype('<i2'))
    return resample_poly(x,1,3)

def infer(x):
    opts=rt.SessionOptions()
    opts.intra_op_num_threads=5
    m=rt.InferenceSession(str(MODEL/'model_quantized.onnx'),opts,providers=['CPUExecutionProvider'])
    z=np.asarray((x-x.mean())/np.sqrt(x.var()+1e-7),np.float32)[None]
    inp={v.name:z if v.type=='tensor(float)' else np.ones(z.shape,dtype=np.int64) for v in m.get_inputs()}
    logits=m.run(None,inp)[0][0]
    return softmax(logits.astype(float),axis=1)

def token(s):
    return re.sub('[1-5ɜː]','',s)
def parse_py(py):
    if py in ('n','ng','m','enng'): return 'm','en'
    ini=re.match('zh|sh|ch|[bpmfdtnlgkhjqxrzcswy]',py)
    ini=ini.group() if ini else ''
    vow=py[len(ini):]
    if ini=='y':vow={'e':'ie','a':'ia','ao':'iao','ou':'iu','uan':'van','u':'v','ue':'ve'}.get(vow,vow)
    if ini=='w' and not vow.startswith('u'):vow='u'+vow
    if ini in ('j','x','q') and vow.startswith('u'):vow='v'+vow[1:]
    if ini in ('z','c','s','zh','ch','sh','r') and vow=='i':vow='ii'
    return ini,vow
V={'a':'a ɑ æ ɐ','o':'o ɔ uo w','e':'ə ɤ e o','i':'i ɪ j','u':'u ʊ w','ii':'i. i̪ i ɨ ə','v':'y yu i','ai':'ai aɪ ɑ a','ao':'ɑu aʊ ɑ ɔ','ei':'ei eɪ e i','ou':'ou oʊ u o','iao':'iɑu ɑu ɑ aʊ','ia':'iɑ ia a ɑ','ie':'iɛ ɛ ie e i','uo':'uo u o ʊ w','ua':'ua a ɑ u','ui':'uei ei u i','uei':'uei ei i e','iu':'iou io ou o u','ong':'onɡ u o ʊ','iong':'onɡ y o','ve':'yə yɛ yæ ɛ y','er':'ər ɚ ə','ian':'iɛ ɛ æ i','van':'yɛ yæ y','un':'u ə','vn':'y u'}
I={'b':'p b','p':'ph p','m':'m n','f':'f','t':'th t','d':'t d','n':'n m','l':'l n','g':'k ɡ','k':'kh k','h':'x h','zh':'ts. tʃ','ch':'ts.h tʃ','sh':'s. ʃ','r':'ʐ ɹ','z':'ts z','c':'tsh ts','s':'s','x':'ɕ ʃ','j':'tɕ dʑ','q':'tɕh tɕ','w':'w','y':'j'}
def vowels(key):
    return V.get(key,V.get(re.sub('ng?$','',key),'ə i a o')).split()

def align(line,x,post,vocab):
    txt=re.findall('[\u3400-\u9fff]',line['text'])
    pronunciations=line.get('pinyin') or lazy_pinyin(''.join(txt))
    if isinstance(pronunciations,str):pronunciations=pronunciations.split()
    assert len(txt)==len(pronunciations),(txt,pronunciations)
    pairs=[parse_py(s) for s in pronunciations]
    times=np.arange(len(post))*.02+.0125
    ids=np.flatnonzero((times>=line['start'])&(times<line['end']))
    times=times[ids]
    p=post[ids]
    count=len(txt)
    labels=[token(s) for s in vocab]
    def prob(tokens):
        return p[:,[j for j,v in enumerate(labels) if j and v in tokens]].sum(axis=1)
    vowel_evidence=prob({s for sub in V.values() for s in sub.split()})
    rms=np.array([np.sqrt(np.mean(x[max(0,int(t*16000)-320):int(t*16000)+320]**2)) for t in times])
    norm=np.clip(rms/(np.percentile(rms,85)+1e-6),0,1)
    # Monotone, constrained nucleus alignment. Silence has nearly no phonetic
    # probability and contributes no syllable duration to the pacing prior.
    clock=np.cumsum(np.clip(norm*4,.04,1))
    clock/=clock[-1]
    scores=[]; trace=[]; n=len(ids)
    for j,(ini,key) in enumerate(pairs):
        v=prob(vowels(key))
        c=prob(I.get(ini,'').split())
        onset=np.max([np.pad(c,(k,0))[:n] for k in range(1,9)],axis=0)
        score=2.5*np.sqrt(v)+1.5*np.sqrt(vowel_evidence)+2*norm+1.2*onset
        score-=.38*(clock*count-j-.5)**2
        if line.get('beats'):
            score=-(times-line['beats'][j])**2*30000
        if j:
            dt=(times[:,None]-times[None,:])
            prev=scores[-1][None,:]-.6*(np.maximum(0,dt-.36)/.30)**2-1.7*(np.maximum(.15-dt,0)/.09)**2
            prev[dt<.074]=-1e8
            trace.append(prev.argmax(axis=1))
            score+=prev.max(axis=1)
        scores.append(score)
    best=[int(scores[-1].argmax())]
    for tr in trace[::-1]:best.append(int(tr[best[-1]]))
    best=best[::-1]
    if np.any(np.diff(best)<=0): raise ValueError('字数和时长不匹配')
    out=[]
    for j,(i,ch,py,(ini,key)) in enumerate(zip(best,txt,pronunciations,pairs)):
        t=times[i]
        if line.get('beats'):t=float(line['beats'][j])
        prev=times[best[j-1]] if j else line['start']-.03
        after=times[best[j+1]] if j+1<count else line['end']+.05
        start=max(line['start'],prev+.042,t-.125)
        con=prob(I.get(ini,'').split())
        cand=np.flatnonzero((times>=start-.01)&(times<t-.015)&(con>.10))
        if len(cand):start=times[cand[np.argmax(con[cand])]]
        else:start=max(start,t-.073)
        tail=min(after-.065,t+.30,line['end'])
        active=np.flatnonzero((times>=t)&(times<=tail)&(norm>.105))
        end=max(t+.035,min(tail,(times[active[-1]]+.055 if len(active) else t+.08)))
        out.append(dict(char=ch,py=py,t=round(float(t),4),on=round(float(start),4),off=round(float(end),4)))
    return out

CHANNELS=['Jaw_Open','Stretch','Round','Pout','Seal','Tongue_Up','Bite']
def pose(key):
    if key in ['a','ia','ua','ai','ao','iao','uai']: return (.65,.14,.015,.0)
    if key in ['ie','ian','ve','van']:return (.46,.54,.02,0)
    if key in ['i','ii','ei','uei','ui','v']:return (.245,.71,0.,0)
    if key in ['ong','iong','u','un','iu','ou','vn']:return (.34,.01,.84,.125)
    if key in ['uo','o']:return (.54,.005,.72,.09)
    if key in ['e','er']:return (.405,.19,.075,0)
    return pose(re.sub('ng?$','',key)) if key.endswith('n') or key.endswith('ng') else (.38,.22,.05,0)
def performance(s,x,lines):
    fps=s['fps']
    # Interpolate the articulators at 240 Hz then sample them once per video frame.
    t=np.arange(0,s['duration'],1/240)
    start=np.zeros(7)
    anchors={0.:start,float(s['duration']):start}
    def key(at,params):anchors[round(float(at),5)]=np.pad(params,(0,7-len(params)))
    stops=[]
    allbeats=sum(lines,[])
    energy=np.sqrt(np.maximum(0,uniform_filter1d(x*x,size=1000)))
    norm=np.percentile(energy,90)+1e-6
    for i,beat in enumerate(allbeats):
        onset,peak,end=beat['on'],beat['t'],beat['off']
        ini,fin=parse_py(beat['py'])
        prev=allbeats[i-1]['off'] if i else 0
        nex=allbeats[i+1]['on'] if i+1<len(allbeats) else s['duration']
        amp=np.clip(energy[round(peak*16000)]/norm,0,1.3)
        val=np.array(pose(fin),float)
        val[0]*=.76+.24*amp
        val[1:]*=.94
        if onset-prev>.08:key(max(prev+.012,onset-.09),start)
        if beat['py'] in ('n','ng','m'):
            val=np.array([.0,0,0,.035,.85])
        if ini in ('b','m','p'):
            close=min(peak-.056,onset-.015)
            key(close-.022,[0,0,0,0,1])
            key(close+.01,[0,0,0,0,1])
            stops.append(close)
        elif ini=='f':key(min(onset,peak-.047),[.11,.12,0,0,0,0,.88])
        elif ini in ('l','d','t','n') and beat['py']!='n':key(min(onset,peak-.05),[.185,.08,0,0,0,.81])
        elif ini in ('x','q','j','sh','zh','ch','s','c','z'):
            key(min(onset,peak-.04),[.125,.34,.02,.0])
        elif ini in ('w','r'):key(min(onset,peak-.04),[.215,.02,.63,.035])
        else:key(min(onset,peak-.05),val*.45)
        key(peak-.009,val)
        duration=end-peak
        tail=val.copy()
        if fin in ('ai','ei','ui','uei','uai'):tail=np.array([.19,.68,0,0])
        if fin in ('ao','iao','ou','iu'):tail=np.array([.26,0,.68,.07])
        if duration>.093:
            key(peak+duration*.28,val*.97)
            key(end-.025,tail*.75)
        if nex-end>.078:key(min(nex-.03,end+.025),start)
    k=sorted(anchors)
    dense=np.stack([np.interp(t,k,channel) for channel in np.stack([anchors[i] for i in k]).T],1)
    dense=gaussian_filter1d(dense,4.9,axis=0)
    time=np.arange(round(fps*s['duration']))/fps
    lip=np.array([np.interp(time+.008,t,a) for a in dense.T]).T
    for at in stops:
        i=max(0,round((at-.008)*fps))
        lip[i,:4]*=.07
        lip[i,4]=.98
    lip[:,0]*=(1-np.clip(lip[:,4],0,1))**1.5
    # Accents follow the actual nucleus timing. The look and wink stay on the
    # authored face action. Add small phrase-specific offsets to that base.
    layers={}
    def accent(when,width,settings):
        weight=np.exp(-.5*((time-when)/width)**2)
        for ch,amount in settings.items():
            layers.setdefault(ch,np.zeros(len(time)))
            layers[ch]+=weight*amount
    for line,beats in zip(s['lines'],lines):
        for n,w,controls in line.get('accents',[]):
            if not 1<=n<=len(beats):raise ValueError('重音字序号越界')
            accent(beats[n-1]['t']-.047,w,controls)
        for b in beats:
            e=min(1.,energy[round(b['t']*16000)]/norm)
            accent(b['t']-.062,.063,dict(Brow_L=.031*e,Brow_R=.038*e))
        if line['text'].endswith(('?','？')):accent(beats[-1]['t'],.205,dict(Arch_R=.105,Brow_R=.16,Wide_R=.065))
    return {'fps':fps,'mouth':{k:v.round(4).tolist() for k,v in zip(CHANNELS,lip.T)},
            'add':{k:v.round(4).tolist() for k,v in layers.items()},'timing':lines}

def substamp(t):
    m=round(t*1000)
    return f'{m//3600000:02}:{m//60000%60:02}:{m//1000%60:02},{m%1000:03}'
