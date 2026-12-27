"""Run from the local GPT-SoVITS runtime. Only the project's synthetic Nyxie voice is used."""
import os,sys,json
from pathlib import Path
sys.dont_write_bytecode=True
root=Path.cwd()
sys.path[:0]=[str(root),str(root/'GPT_SoVITS')]
import numpy as np
from scipy.io import wavfile
import torch
from TTS_infer_pack.TTS import TTS,TTS_Config

def run(job):
    spec=json.loads(job.read_text(encoding='utf8'))
    work=job.parent
    torch.set_num_threads(5)
    use_gpu=torch.cuda.is_available() and torch.cuda.mem_get_info()[0]>2800*1024*1024
    version='v2Pro'
    opts=dict(TTS_Config.default_configs[version])
    opts.update(device='cuda' if use_gpu else 'cpu',is_half=use_gpu,version=version)
    config=TTS_Config({'custom':opts})
    config.configs_path=str(work/'voice-settings.yaml')
    model=TTS(config)
    ref=work/'reference.wav'
    sr,voice=wavfile.read(spec['reference'])
    wavfile.write(ref,sr,voice[int(.32*sr):int(6.18*sr)])
    for i,line in enumerate(spec['lines']):
        params=dict(text=line,text_lang='all_zh',prompt_lang='all_zh',prompt_text='嗨，我是夜希。你猜，猫走路为什么这么轻？',
                    ref_audio_path=str(ref),top_k=12,top_p=.9,temperature=.83,text_split_method='cut0',
                    batch_size=1,split_bucket=False,speed_factor=1.0,fragment_interval=.16,
                    seed=spec['seed']+i,parallel_infer=True,repetition_penalty=1.35,
                    return_fragment=False,streaming_mode=False)
        rate,values=next(model.run(params))
        if not np.any(values): raise RuntimeError('第 %d 句合成失败'%(i+1))
        wavfile.write(work/('line-%03d.wav'%i),rate,values)
        print('SPOKEN',i+1,rate,len(values)/rate,flush=True)
if __name__=='__main__':run(Path(sys.argv[1]))

