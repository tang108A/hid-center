"""F25. CPU-only local classifiers. No remote file access, no phone control."""
from pathlib import Path
import csv, sys, subprocess, threading, json, hashlib
from functools import lru_cache
HOME=Path(__file__).resolve().parents[2]
MODEL=HOME/'_internal/f25'
FF=HOME/'ffmpeg.exe'
LOCK=threading.RLock()

@lru_cache(None)
def engine(key):
    if key not in ('yamnet','vision_model_quantized'): raise ValueError('未知模型')
    if str(MODEL) not in sys.path: sys.path.append(str(MODEL))
    import numpy as np
    import onnxruntime as ort
    ort.disable_telemetry_events()
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=1
    opts.inter_op_num_threads=1
    return np,ort.InferenceSession(str(MODEL/(key+'.onnx')),sess_options=opts,providers=['CPUExecutionProvider'])

@lru_cache(None)
def labels():
    with (MODEL/'labels.csv').open(encoding='utf-8-sig',newline='') as f:
        return [x['display_name'] for x in csv.DictReader(f)]

def ff(args,timeout=45):
    r=subprocess.run([str(FF),'-nostdin','-hide_banner','-loglevel','error','-xerror',*args],
        capture_output=True,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if r.returncode or not r.stdout:raise ValueError('本机解码失败 '+r.stderr.decode('utf8','replace')[-120:])
    return r.stdout

def pcm(p,limit=31):
    np,_=engine('yamnet')
    raw=ff(['-protocol_whitelist','file,pipe','-i',str(p),'-t',str(limit),'-vn','-ac','1','-ar','16000','-f','s16le','-'])
    return np.frombuffer(raw,dtype='<i2').astype('float32') / 32768

def hear(x):
    np,model=engine('yamnet')
    if len(x)<80: raise ValueError('声音不足 5 毫秒')
    # Feed the actual signal. Short effects are centred in the model's first window.
    if len(x)<15600:
        diff=15600-len(x);x=np.pad(x,(diff//2,diff-diff//2))
    scores=model.run(['output_0'],{'waveform':x})[0]
    peak=scores.max(axis=0)
    if peak.size!=521 or not np.isfinite(peak).all(): raise ValueError('异常声音模型结果')
    ids=np.argsort(-peak)[:6]
    return dict(model='YAMNet',windows=len(scores),voice=round(float(peak[:46].max()),4),
        music=round(float(peak[132:277].max()),4),
        top=[dict(id=int(i),label=labels()[int(i)],score=round(float(peak[i]),4)) for i in ids])

def acoustics(x):
    np,_=engine('yamnet')
    v=np.abs(x)
    db=lambda a:round(float(20*np.log10(max(1/32768,float(a)))),2)
    return dict(audio=True,full_decode=len(x)<31*16000,duration=round(len(x)/16000,4),
        samples=len(x),decoded_seconds=round(len(x)/16000,4),sample_rate=16000,
        rms_db=db(np.sqrt((x*x).mean())),peak_db=db(v.max()),active_ratio=round(float((v>=.00965).mean()),4),
        silence_ratio=round(float((v<.00098).mean()),4),clipping=bool(v.max()>=32767/32768))

def detect(p):
    x=pcm(p);metrics=acoustics(x)
    if metrics['duration']>30:raise ValueError('源文件超出短音效时长')
    return metrics,hear(x)

@lru_cache(None)
def scenes():
    np,_=engine('vision_model_quantized')
    bank=json.loads((MODEL/'scenes.json').read_text('utf8'))
    return list(bank),np.asarray(list(bank.values()),dtype='float32')

def see(path,photo=False,green=False):
    np,net=engine('vision_model_quantized')
    names,bank=scenes()
    scale='scale=224:224:force_original_aspect_ratio=decrease,pad=224:224:(ow-iw)/2:(oh-ih)/2:color=0x777777,format=rgb24'
    if not green:scale='scale=224:224:force_original_aspect_ratio=increase,crop=224:224,format=rgb24'
    buf=ff([*(['-ss','0.15'] if green else []),'-protocol_whitelist','file,pipe','-i',str(path),'-an','-vf',('' if photo else 'fps=1,')+scale,
            '-frames:v','1' if photo else '6','-threads','1','-f','rawvideo','-'])
    frames=np.frombuffer(buf,np.uint8).reshape(-1,224,224,3)
    if len(frames)<(1 if photo else 4):raise ValueError('抽取成片画面不足')
    results=[]
    mean=np.array([.48145466,.4578275,.40821073],dtype='float32')
    std=np.array([.26862954,.26130258,.27577711],dtype='float32')
    for i,frame in enumerate(frames):
        if green:
            rgb=frame.astype('int16')
            mask=(rgb[:,:,1]-np.maximum(rgb[:,:,0],rgb[:,:,2])>24)&(rgb[:,:,1]>65)
            padding=(rgb==119).all(axis=2)
            yy,xx=np.nonzero(~(mask|padding))
            if len(xx)<32:continue
            frame=frame.copy()
            frame[mask]=119
            x0,x1=np.percentile(xx,[1,99]);y0,y1=np.percentile(yy,[1,99])
            side=max(x1-x0,y1-y0,8)*1.09
            offsets=np.linspace(-side/2,side/2,224)
            yi=np.rint((y0+y1)/2+offsets).astype(int)
            xi=np.rint((x0+x1)/2+offsets).astype(int)
            frame=frame[yi.clip(0,223)[:,None],xi.clip(0,223)]
            frame[(yi<0)|(yi>=224)]=119
            frame[:,(xi<0)|(xi>=224)]=119
        x=((frame.astype('float32')/255-mean)/std).transpose(2,0,1)[None]
        v=net.run(None,{'pixel_values':x})[0][0]
        sim=bank@(v/np.linalg.norm(v))
        if not np.isfinite(sim).all():raise ValueError('画面特征异常')
        idx=np.argsort(-sim)[:2]
        center=frame[28:196,66:158]
        results.append(dict(second=0 if photo else i+.5,contrast=round(float(center.std()),2),
                    matches=[dict(label=names[j],similarity=round(float(sim[j]),4)) for j in idx]))
    return dict(model='CLIP ViT-B/32',frames=results,metric='cosine',classes=len(names))

def classify_window(task,start,end,role,source,clip):
    mixed=hear(clip)
    if source!='effect' or not task.get('script'):return mixed,{}
    fx=next((f for f in task['sound_effects'] if f['label']==role and abs(f['at']-start)<.01 and abs(f['seconds']-(end-start))<.01),None)
    if not fx:raise ValueError('缺少和混音时间线匹配的效果源')
    np,_=engine('yamnet')
    raw=ff(['-ss',str(fx['start']),'-t',str(fx['seconds']),'-protocol_whitelist','file,pipe','-i',str(fx['path']),'-vn','-ac','1','-ar','16000','-f','s16le','-'])
    isolated=hear(np.frombuffer(raw,dtype='<i2').astype('float32')/32768)
    return isolated,dict(mix_prediction=mixed,analysis='单独音效源',effect_sha=fx['sha'])

def inspect_result(task,path,segments):
    with LOCK:
        photo=task['platform']=='xhs'
        video=see(path,photo)
        hard=[];warnings=[];sound=[]
        if all(f['contrast']<2 for f in video['frames']):hard.append('抽样画面中心持续空白')
        video['revision']='F26'
        certain=[f['matches'][0]['label'] for f in video['frames'] if f['matches'][0]['similarity']>=.245 and f['matches'][0]['similarity']-f['matches'][1]['similarity']>=.01]
        video['candidates']=list(dict.fromkeys(certain)) or ['场景不确定']
        if certain.count('手机截图')>len(video['frames'])/2:
            warnings.append('多处特征接近手机截图，场景分类仅供参考')
        if not photo:
            x=pcm(path)
            if not segments:hard.append('角色音轨缺失')
            for start,end,role,source in segments:
                clip=x[round(start*16000):round(end*16000)]
                if len(clip)<80:hard.append((role or '前景')+'音轨缺失');continue
                metrics=acoustics(clip)
                pred,more=classify_window(task,start,end,role,source,clip)
                sound.append(dict(role=role,source=source,start=start,end=end,rms_db=metrics['rms_db'],**pred,**more))
                if metrics['rms_db'] < -52:hard.append((role or '前景')+'音轨近乎静音')
                if (pred['music'] if source=='tts' else max(pred['voice'],pred['music']))>=.55:warnings.append((role or '前景')+'可能含人声或音乐')
        return dict(vision=video,audio=sound,audio_applicable=not photo,hard_faults=hard,warnings=warnings,
                    input_sha=task['result']['sha'],scope='成片抽帧和分段听音。F26 音效另查原片段，响度按成片测量。场景相似度不用于认定身份或授权')
