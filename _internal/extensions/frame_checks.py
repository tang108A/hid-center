"""Offline recognition for private single-image acceptance. Ambiguity always stops."""
import io, math, unicodedata
from PIL import Image, ImageOps, ImageChops, ImageStat

def norm(x):
    return ''.join(c for c in unicodedata.normalize('NFKC',str(x or '')).lower() if c.isalnum())

def readable(x):
    # OCR may split the Latin test prefix or read capital I as l.
    return norm(x).replace('hldqa','hidqa').replace('hidqai2','hidqa12')

def matches(raw, filename, platform, gallery=False):
    video=str(filename).lower().endswith('.mp4')
    if video:
        if platform!='douyin':return None
        import hashlib
        from pathlib import Path
        from line_delivery26 import cover
        src=cover(str(filename),hashlib.sha256(Path(filename).read_bytes()).hexdigest())
    else:
        with Image.open(filename) as im:src=im.copy()
        if src.width*src.height > 24000000:raise RuntimeError("图片像素过大")
        src=ImageOps.exif_transpose(src).convert('RGB')
    with Image.open(io.BytesIO(raw)) as frame:
        if frame.width>=frame.height or frame.width*frame.height>14000000:return None
        small=frame.convert("RGB").resize((144,round(144*frame.height/frame.width)))
    w,h=small.size
    if platform=='xhs_post' and not video:
        configs=[(.253,y,size,ratio) for y in [i/400 for i in range(185,294,2)] for size in (.475,.485) for ratio in (.79,.75,src.width/src.height) if .5<=ratio<=1.55]
    elif gallery:
        # Only look in the first photo slot. Never fall back to an unverified grid tap.
        configs=[(1/(2*n),u,n0,1) for n in (3,4) for u in (.195,.203,.210,.215,.22,.224,.226,.229,.233,.237,.242,.248,.254) for n0 in (1/n,.96/n)]
    elif video:
        configs=[(x,y,width,ratio) for x in (.12,.145,.17,.82,.845,.87)
                 for y in (.122,.144,.166,.188,.21,.232) for width in (.155,.185,.215,.245)
                 for ratio in (.5625,.75)]
        configs.extend((.5,y,size,.75) for y in (.174,.18,.184,.19,.196) for size in (.40,.412,.424))
    elif platform=='xhs':
        configs=[(x,y,size,1) for x in (.117,.128,.14,.148) for y in (.12,.128,.136,.143,.151,.158,.165,.172) for size in (.16,.18,.196,.212,.225)]
    else:
        configs=[(.50,y,width,aspect) for y in (.163,.17,.18,.19) for width in (.64,.68,.72,.76) for aspect in (1.5,1.66,1.85,2)]
    templates={}
    best=None
    for x,y,frac,ratio in configs:
        a=round(frac*w);b=round(a/ratio)
        ox,oy=round(x*w-a/2),round(y*h-b/2)
        if ox<0 or oy<0:continue
        if ratio not in templates:
            templates[ratio]=ImageOps.fit(src,(round(32*ratio),32),method=Image.Resampling.LANCZOS).resize((16,16))
        ref=templates[ratio]
        sample=small.crop((ox,oy,ox+a,oy+b)).resize((16,16))
        # Ignore corner overlays (edit, selection and remove icons).
        delta=ImageChops.difference(ref,sample)
        mask=Image.new("L",(16,16),255)
        for u in (0,12):
            for v in (0,12):mask.paste(0,(u,v,u+4,v+4))
        spread=max(ImageStat.Stat(ref,mask).stddev)
        if spread<16:continue
        err=sum(ImageStat.Stat(delta,mask).mean)/3
        if err>min(20,spread*.44):continue
        if best is None or err<best[0]:best=(err,x,y)
    return best

def buttons(rows, labels, low=.84, high=.982, left=.4):
    return [z for z in rows if z['y']>=low and z['y']<high and z['x']>left and norm(z['text']) in labels]

def private_row(rows,platform):
    options=[norm(r['text']) for r in rows if .58<r['y']<.875 and r['x']<.44]
    if any('公开' in x or '所有人可见' in x or '互关好友可见' in x for x in options):return False
    if platform=='xhs':return options.count('仅自己可见')==1
    return sum(s in ('私密仅自己可见','a私密仅自己可见','仅自己可见') for s in options)==1

def caption(rows,platform,title,body,video=False):
    if video:
        captions=[r for r in rows if .077<r['y']<.52 and r['x']<.80 and norm(r['text']) not in ('编辑封面','选择封面','选封面','作品描述','发布视频')]
        sequence=sorted(captions,key=lambda r:(round(r['y']*90),r['x']))
        target=readable(title)+readable(body)
        # Require whole OCR rows. Reject a partial caption or an appended suffix.
        for i,r in enumerate(sequence):
            if not readable(r['text']) or not target.startswith(readable(r['text'])):continue
            val=''
            for j,z in enumerate(sequence[i:],i):
                if j>i and z['y']-sequence[j-1]['y']>.092:break
                val+=readable(z['text'])
                if val==target:
                    return (j==len(sequence)-1 or sequence[j+1]['y']-z['y']>.045 or norm(sequence[j+1]['text']) in ('话题','朋友','添加话题','添加位置','谁可以看'))
                if not target.startswith(val):break
        return False
    start,end=(.18,.54) if platform=='xhs' else (.30,.507)
    lines=sorted([r for r in rows if start<r['y']<end and r['x']<.86],key=lambda z:(round(z['y']*100),z['x']))
    names=[i for i,r in enumerate(lines) if readable(r['text'])==readable(title)]
    if not names or not readable(body):return False
    return any(readable(''.join(z['text'] for z in lines[i+1:]))==readable(body) for i in names)

def publish_button(rows,raw,platform,scan,video=False):
    labels=('发布笔记','发笔记') if platform=='xhs' else (('发作品','发布') if video else ('发作品',))
    found=buttons(rows,labels)
    if not found and platform=='douyin':
        pic=Image.open(io.BytesIO(raw)).convert("RGB")
        w,h=pic.size
        box=pic.crop((round(w*.49),round(h*.878),round(w*.982),round(h*.966)))
        img=box.getchannel('G').point(lambda x:0 if x>160 else 255)
        buf=io.BytesIO();img.resize((img.width*2,img.height*2)).save(buf,'PNG')
        found=[dict(x=.49+.492*z.get('cx',z['x']),y=.878+.088*z.get('cy',z['y'])) for z in scan(buf.getvalue()) if norm(z['text']) in ('发作品','0发作品')]
    if len(found)!=1:raise RuntimeError("未识别到唯一发布按钮")
    b=found[0];x,y=b.get('cx',b['x']),b.get('cy',b['y'])
    if not (.48<x<.96 and .86<y<.97):raise RuntimeError("发布按钮位置异常")
    pic=Image.open(io.BytesIO(raw)).convert('RGB')
    colors=list(pic.crop((int((x-.05)*pic.width),int((y-.012)*pic.height),int((x+.05)*pic.width),int((y+.012)*pic.height))).resize((20,10)).getdata())
    if sum(r>165 and r-g>65 and r-b>28 for r,g,b in colors)<75:raise RuntimeError('发布按钮颜色未通过复核')
    return dict(x=x,y=y)

def first_private_video(raw,filename):
    # Owner-only grid. Compare first tile to the original frame before opening it.
    from line_delivery26 import cover
    from pathlib import Path
    import hashlib
    p=Path(filename)
    src=cover(str(p),hashlib.sha256(p.read_bytes()).hexdigest())
    im=Image.open(io.BytesIO(raw)).convert('RGB').resize((180,410))
    for aspect in (.75,.5625,1.0):
        ref=ImageOps.fit(src,(60,round(60/aspect))).resize((18,24))
        if max(ImageStat.Stat(ref).stddev)<24:continue
        for top in range(32,154,2):
            box=im.crop((0,top,60,top+round(60/aspect))).resize((18,24))
            diff=ImageChops.difference(ref,box)
            if sum(ImageStat.Stat(diff.crop((2,4,16,20))).mean)/3<17:return (.16,(top+30)/410)

def caption_parts(rows,title,body,focus=False):
    if not rows:return False,False
    readings=rows[0].get('readback_focus' if focus else 'readback_page',[])
    title_ok=any(v and readable(v[0])==readable(title) for v in readings)
    def full(v):
        s=unicodedata.normalize('NFKC',''.join(v[1:]))
        expect=unicodedata.normalize('NFKC',body)
        return ''.join(s.split())==''.join(expect.split())
    return title_ok,any(len(v)>1 and full(v) for v in readings)
