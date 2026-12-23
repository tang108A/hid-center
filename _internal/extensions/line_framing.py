"""F32-03: look at every shot's key frames for cut-off subjects and leftover green. Read only."""
from pathlib import Path
import subprocess
WIDTH=180
# Hard limits are deliberately loose: a false alarm wastes good material. Smaller problems become warnings.
LOST=(.12,.35);EDGE=(.10,.30);FRINGE=(.12,.35)

def moments(shots):
    """First frame, middle of each shot, both sides of every cut, last frame. Finished-cut time."""
    last=shots[-1]['at']+shots[-1]['seconds'];times={0.,round(last-.04,3)}
    for i,s in enumerate(shots):
        times.add(round(s['at']+s['seconds']/2,3))
        if i:times|={round(s['at']-.04,3),round(s['at']+.04,3)}
    return sorted(times)

def picture(path,at,width,height):
    import line_senses as senses
    np,_=senses.engine('yamnet')
    raw=senses.ff(['-ss',f'{max(0,at):.3f}','-protocol_whitelist','file,pipe','-i',str(path),'-frames:v','1','-an',
                   '-vf',f'scale={width}:{height}','-f','rawvideo','-pix_fmt','rgb24','-'],15)
    return np,np.frombuffer(raw[:width*height*3],np.uint8).reshape(height,width,3).astype('int16')

def measure(np,rgb,crop):
    """Shares of the subject lost by the crop, touching the source edge, and tinted green after keying."""
    r,g,b=rgb[:,:,0],rgb[:,:,1],rgb[:,:,2]
    screen=(g>50)&(g>r*1.22)&(g>b*1.22)&(g-np.maximum(r,b)>20)
    subject=~screen&(rgb.max(axis=2)>24);total=int(subject.sum())
    if total<subject.size*.003:return None
    h,w=subject.shape;x,y,cw,ch=crop or (0,0,1,1)
    keep=np.zeros_like(subject);keep[round(y*h):round((y+ch)*h),round(x*w):round((x+cw)*w)]=True
    sides=np.concatenate([subject[:,0],subject[:,-1]])
    # The rim is where keying leaves a green outline.
    inner=subject.copy();inner[1:]&=subject[:-1];inner[:-1]&=subject[1:];inner[:,1:]&=subject[:,:-1];inner[:,:-1]&=subject[:,1:]
    solid=subject&~inner;deep=inner
    tint=(g-np.maximum(r,b)>12)&deep
    return dict(lost=round(float((subject&~keep).sum()/total),3),edge=round(float(sides.mean()),3),
                fringe=round(float(tint.sum()/max(1,deep.sum())),3),rim=int(solid.sum()))

def inspect(t):
    from line_maker import green_subject_crop
    from story_api import probe
    rows=[]
    for layer in t['layers']:
        if layer.get('role')!='绿幕':continue
        path=Path(layer['path']);info=probe(path);height=max(16,round(WIDTH*info['h']/info['w']))
        crop=green_subject_crop(path,float(layer['start']),layer['seconds']+.32);frames=[];worst=dict(lost=0,edge=0,fringe=0);missing=[]
        for at in moments(t['shots']):
            shot=next(s for s in reversed(t['shots']) if s['at']<=at)
            if layer['label'] not in shot['cast'] or at+.32<layer['at']:continue
            # Finished time runs 0.32 s ahead of the source, and the last blend returns to the head.
            source=layer['start']+at+.32-(layer['at']+.32 if layer['at'] else 0)
            np,rgb=picture(path,source,WIDTH,height);found=measure(np,rgb,crop)
            if not found:missing.append(at);continue
            frames.append(dict(at=at,view=shot['view'],**found))
            for k in worst:worst[k]=max(worst[k],found[k])
        hard=[];warnings=[]
        for k,limit,text in (('lost',LOST,'动作幅度大，主体被裁掉'),('edge',EDGE,'原素材左右边缘切到主体'),('fringe',FRINGE,'主体残留绿色')):
            bad=[f for f in frames if f[k]>limit[1]]
            # One bad frame can be a decoding or motion blur accident. Two mean the clip is unsuitable.
            if len(bad)>1:hard.append(layer['label']+text+'，需换素材')
            elif worst[k]>limit[0]:warnings.append(layer['label']+text+'，最高 '+str(round(worst[k]*100))+'%')
        if len(missing)>1:hard.append(layer['label']+'在关键画面中看不到主体')
        rows.append(dict(label=layer['label'],sha=layer.get('sha',''),frames=frames,worst=worst,missing=missing,hard=hard,warnings=warnings))
    return rows
