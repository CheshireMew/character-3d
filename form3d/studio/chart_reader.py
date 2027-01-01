"""Find labelled regions in local lecture slides. No third-party service."""
import sys, os, json, base64, re, math
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.extend(['D:/Tools/MediaFlow/.venv/Lib/site-packages',os.environ.get('NYXIE_OCR_LIB','D:/Tools/python-libs/nyxie-ocr')])
import numpy as np
import cv2
from rapidocr_onnxruntime import RapidOCR
cv2.setNumThreads(2)

def metric(s):
    m=re.fullmatch(r'[￥¥$]?([+−-]?\d[\d,]*(?:\.\d+)?)\s*([%％分钟小时元万亿页个次天人本秒公里件]*)',s)
    if not m:return None
    return float(m[1].replace(',','').replace('−','-'))

def image_rows(engine,src):
    binary=base64.b64decode(src.split(',',1)[1],validate=True)
    img=cv2.imdecode(np.frombuffer(binary,dtype=np.uint8),cv2.IMREAD_UNCHANGED)
    if img is None:raise ValueError('无法读图')
    if img.ndim==2:img=cv2.cvtColor(img,cv2.COLOR_GRAY2BGR)
    h,w=img.shape[:2]
    if w<40 or h<40:raise ValueError('图表分辨率太小')
    k=min(1920/max(w,h),max(1,1100/max(w,h)))
    img=cv2.resize(img,(round(w*k),round(h*k)),interpolation=cv2.INTER_AREA if k<1 else cv2.INTER_CUBIC)
    if img.shape[2]==4:
        a=img[:,:,3:].astype('float32')/255
        img=(a*img[:,:,:3]+255*(1-a)).astype('uint8')
    H,W=img.shape[:2]
    result,_=engine(img,use_cls=False)
    words=[]
    for quad,s,score in result or []:
        s=re.sub(r'\s+','',s)
        if not s or score<.52:continue
        b=np.asarray(quad)/[W,H]
        x,y=np.maximum(0,b.min(0));right,bottom=np.minimum(1,b.max(0))
        words.append(dict(label=s,score=round(float(score),3),u=round(float(x+right)/2,5),v=round(float(y+bottom)/2,5),
                          box=[round(float(k),5) for k in (x,y,right-x,bottom-y)]))
    return img,words,w/h

def shapes(img):
    # A filled bar is a dense rectangle with a baseline shared by other
    # rectangles. Thin plot lines, grid lines and character strokes fail it.
    H,W=img.shape[:2]
    hsv=cv2.cvtColor(img,cv2.COLOR_BGR2HSV)
    bg=np.median(img[::12,::12,:],axis=(0,1))
    contrast=np.linalg.norm(img.astype('float32')-bg,axis=2)
    mask=((contrast>55)&((hsv[:,:,1]>42)|(contrast>130))).astype('uint8')
    out=[]
    for vertical in [True,False]:
        mat=cv2.morphologyEx(mask,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(max(4,int(.008*W)),max(4,int(.008*H)))))
        components=cv2.connectedComponentsWithStats(mat,8)[2]
        bars=[]
        for x,y,w,h,area in components[1:]:
            if area/(w*h)<.77 or w<.012*W or h<.012*H or w>.84*W or h>.83*H:continue
            if vertical and (w>.27*W or h<.034*H):continue
            if not vertical and (h>.26*H or w<.045*W):continue
            bars.append([float(x/W),float(y/H),float(w/W),float(h/H)])
        edge=lambda a:a[1]+a[3] if vertical else a[0]
        width=lambda a:a[2] if vertical else a[3]
        groups=[[r for r in bars if abs(edge(r)-edge(a))<.014 and .66<width(r)/width(a)<1.46] for a in bars]
        group=max(groups,key=lambda g:sum(b[2]*b[3] for b in g),default=[])
        if len(group)>=2:out.append((vertical,group))
    return max(out,key=lambda a:sum(b[2]*b[3] for b in a[1]),default=(True,[]))

def inspect(engine,source):
    img,words,ratio=image_rows(engine,source['src'])
    top=[o for o in words if o['v']<.22 and metric(o['label']) is None and not o['label'].startswith('单位')]
    title=max(top,key=lambda a:a['box'][3]*min(1,len(a['label'])/4),default=None)
    unit=next((o['label'][2:].lstrip(':：') for o in words if o['label'].startswith('单位')),'')
    if title:title['heading']=True
    vertical,bars=shapes(img)
    used=set();marks=[]
    for x,y,w,h in sorted(bars,key=lambda a:a[0] if vertical else a[1]):
        u,v=(x+w/2,y) if vertical else (x+w,y+h/2)
        labels=[];nums=[]
        for i,o in enumerate(words):
            if i in used or o.get('heading'):continue
            a,b=o['u'],o['v']
            dist=abs(a-u) if vertical else abs(b-v)
            if dist>max(.026,(w if vertical else h)*.69):continue
            tail=b-y-h if vertical else x-a
            lead=y-b if vertical else a-u
            if .002<tail<.17:labels.append((tail+dist*1.8,i))
            if -.07<lead<.17 and metric(o['label']) is not None:nums.append((abs(lead)+dist*1.8,i))
        if not labels:continue
        label=min(labels)[1];used.add(label)
        m=dict(words[label],u=round(u,5),v=round(v,5),shape='bar')
        if nums:
            num=min(nums)[1];used.add(num)
            m.update(value=metric(words[num]['label']),score=min(m['score'],words[num]['score']),box=words[num]['box'])
        else:m.pop('box',None)
        marks.append(m)
    if len(marks)<2:used.clear();marks=[]
    for i,o in enumerate(words):
        if i in used or o.get('heading') or o['label'].startswith('单位'):continue
        val=metric(o['label'])
        if val is not None:o['value']=val
        o['shape']='text';marks.append(o)
    return dict(title=title['label'] if title else Path(source['name']).stem,ratio=round(ratio,6),unit=unit,marks=marks)

if __name__=='__main__':
    data=json.load(sys.stdin)
    engine=RapidOCR(intra_op_num_threads=3,inter_op_num_threads=1,use_cls=False,max_side_len=1680,text_score=.52)
    print(json.dumps([inspect(engine,source) for source in data],ensure_ascii=False))

