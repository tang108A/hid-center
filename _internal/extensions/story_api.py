"""Offline story assembly. No model, publication, account or phone clients."""
from pathlib import Path
import concurrent.futures, datetime, difflib, hashlib, json, os, random, re, shutil, sqlite3, subprocess, threading, uuid
from contextlib import contextmanager
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
from PIL import Image
try:
    from .story_content_rules import ACTIONS, BUSINESS, make_choices, validate_edit, validate_plan
except ImportError:
    from story_content_rules import ACTIONS, BUSINESS, make_choices, validate_edit, validate_plan

HOME=Path(__file__).resolve().parents[2]
ROOT=Path(r"D:\霖哥内容工厂素材库")
PATHS=('1咸鱼购买素材','2微信原素材','3咸鱼购买的表情、转场','4小红书原素材')
WORK=HOME/'data'/'factory_f6'
FF=HOME/'ffmpeg.exe'
router=APIRouter(prefix='/factory-v6')
LOCK=threading.Lock()
VER='20261216-F9'
HEAD={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Cross-Origin-Resource-Policy':'same-site'}
def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def pack(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(f):
    with f.open('rb') as r:return hashlib.file_digest(r,'sha256').hexdigest()
def fail(s):raise HTTPException(409,s)
@contextmanager
def exclusive():
    if not LOCK.acquire(False):fail('正在处理上一个操作，请稍后再试')
    try:yield
    finally:LOCK.release()
@contextmanager
def db():
    WORK.mkdir(exist_ok=True,parents=True)
    c=sqlite3.connect(WORK/'index.db',timeout=6)
    try:
        with c:
            c.executescript('''CREATE TABLE IF NOT EXISTS files(id text primary key, info text);
            CREATE TABLE IF NOT EXISTS tags(sha text primary key, info text);
            CREATE TABLE IF NOT EXISTS batches(id text primary key, created text, info text);
            CREATE TABLE IF NOT EXISTS samples(id text primary key, info text, frozen text default '', metrics text default '{}');''')
            yield c
    finally:c.close()
def one(c,sql,key):
    row=c.execute(sql,(key,)).fetchone()
    if not row:fail('记录不存在，请刷新后重选')
    return json.loads(row[0])
def path_for(rel):
    path=ROOT/rel
    if Path(rel).parts[0] not in PATHS or not path.is_file() or path.resolve()!=path or path.is_symlink():fail('素材已移动或路径无效，请重新扫描')
    return path
def ff(args,cwd=None,limit=15,probe=False):
    try:
        r=subprocess.run([str(FF),'-nostdin','-hide_banner','-y',*map(str,args)],cwd=cwd,capture_output=True,timeout=limit,creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError,subprocess.TimeoutExpired):
        fail('FFmpeg 未就绪或处理超时，请检查文件和片段长度')
    log=r.stderr.decode('utf8','replace')
    if r.returncode and not probe:
        raise HTTPException(409,'素材解码或合成失败，请检查文件和编码格式。'+log[-220:])
    return log
def probe(f):
    log=ff(['-protocol_whitelist','file,pipe','-i',f],probe=True)
    t=re.search(r'Duration: (\d+):(\d+):([\d.]+)',log)
    duration=round(sum(float(x)*n for x,n in zip(t.groups(),[3600,60,1])),3) if t else 0.
    k=re.search(r'Video: .+? (\d{2,5})x(\d{2,5})',log)
    w,h=(int(k[1]),int(k[2])) if k else (0,0)
    if re.search(r'rotation of -?(?:90|270)\.',log):w,h=h,w
    return dict(duration=duration,w=w,h=h,audio='Audio:' in log)
def inspect_file(path):
    rel=str(path.relative_to(ROOT))
    try:
        path=path_for(rel)
        stat=path.stat()
        kind={'.gif':'gif','.jpg':'image','.jpeg':'image','.png':'image','.webp':'image','.mp4':'video','.mov':'video','.m4a':'audio','.wav':'audio','.mp3':'audio','.aac':'audio'}.get(path.suffix.lower(),'hold')
        x=dict(id=hashlib.sha256(rel.encode()).hexdigest()[:24],rel=rel,group=PATHS.index(Path(rel).parts[0])+1,sha=digest(path),size=stat.st_size,mtime=str(stat.st_mtime_ns),kind=kind,duration=0,w=0,h=0,audio=False)
        if kind in ('video','audio'):
            x.update(probe(path))
            if not x['duration'] or (kind=='audio' and not x['audio']) or (kind=='video' and not x['w']):x['kind']='hold'
        elif kind in ('image','gif'):
            with Image.open(path) as im:
                if im.format not in ('JPEG','GIF','PNG','WEBP'):x['kind']='hold'
                x['w'],x['h']=im.size
                if im.getexif().get(274,1) in (5,6,7,8):x['w'],x['h']=im.height,im.width
        return x
    except Exception:return dict(error=rel)
def asset(c,key,verify=True):
    x=one(c,'select info from files where id=?',key)
    if x['kind']=='hold':fail('压缩包、LIVP 或解码失败的素材请先拆分检查')
    f=path_for(x['rel'])
    if str(f.stat().st_mtime_ns)!=x['mtime'] or f.stat().st_size!=x['size'] or (verify and digest(f)!=x['sha']):fail('原素材已变动，请重新扫描')
    row=c.execute('select info from tags where sha=?',(x['sha'],)).fetchone()
    x['tags']=json.loads(row[0]) if row else {}
    return x
def sample(row):
    x=json.loads(row[0]);x.update(frozen=row[1],metrics=json.loads(row[2]));return x
@router.get('/library')
def library():
    with db() as c:
        tags={k:json.loads(v) for k,v in c.execute('select sha,info from tags')}
        items=[json.loads(r[0]) for r in c.execute('select info from files order by rowid')]
        counts={}
        for x in items:counts[x['sha']]=counts.get(x['sha'],0)+1
        for x in items:x.update(tags=tags.get(x['sha'],{}),copies=counts[x['sha']])
        samples=[sample(r) for r in c.execute('select info,frozen,metrics from samples order by rowid desc limit 120')]
        for z in samples:z.pop('candidates',None)
        import studio_v9 as plus
        studio=plus.summary(c,samples)
        for z in samples:
            z['live_tracks']=len(plus.audio(z))
            if z.get('imported'):z['check']=plus.report(c,z)
        return dict(studio=studio,items=items,root=str(ROOT),groups=PATHS,samples=samples,recipes=[t['name'] for t in studio['templates'] if t['enabled']],scenes=list(SCENES),story_rules={k:{'identity':v['identity'],'roles':sorted(v['roles']),'scenes':sorted(v['scenes'])} for k,v in BUSINESS.items()},actions=list(ACTIONS),version=VER,duplicates=len(items)-len(counts),exists=ROOT.is_dir())
@router.post('/scan')
def scan():
    with exclusive():
        if not ROOT.is_dir():fail('素材库不在线，保留上一次的索引')
        files=[]
        for group in PATHS:
            base=ROOT/group
            if not base.is_dir() or base.resolve()!=base:continue
            files.extend(sorted(p for p in base.rglob('*') if p.is_file() and not p.name.startswith(('~','.')) and p.name.lower()!='thumbs.db'))
        with concurrent.futures.ThreadPoolExecutor(3) as pool:rows=list(pool.map(inspect_file,files))
        ok=[r for r in rows if r.get('id')]
        if not ok:fail('未发现可索引的文件，保留旧索引')
        with db() as c:
            c.execute('delete from files')
            c.executemany('insert into files values(?,?)',[(x['id'],pack(x)) for x in ok])
        return dict(total=len(ok),errors=[x['error'] for x in rows if x.get('error')])
class Model(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True,allow_inf_nan=False)
class Tag(Model):
    scene:str=Field('',max_length=24)
    note:str=Field('',max_length=170)
    mood:str=Field('',max_length=20)
    rights:Literal['待核对','仅内部','已核对']='待核对'
    proof:str=Field('',max_length=200)
    scope:str=Field('',max_length=100)
@router.post('/asset/{key}')
def annotate(key:str,data:Tag):
    with exclusive(),db() as c:
        a=asset(c,key)
        if data.scene and data.scene not in SCENES:fail('场景无效')
        if data.rights=='已核对' and not (data.scope and data.proof):fail('需记录授权依据与用途')
        c.execute('insert or replace into tags values(?,?)',(a['sha'],pack(dict(**data.model_dump(),updated=now()))))
        return {'ok':True}

ENCODER=threading.Semaphore(2)
def compatible(x):
    f=path_for(x['rel'])
    if x['kind']!='video' or x['group']!=2:return f
    # Use a shared, fingerprint-addressed browser proxy for HEVC phone clips.
    folder=WORK/'proxy'
    folder.mkdir(exist_ok=True,parents=True)
    proxy=folder/(x['sha']+'.mp4')
    if proxy.exists():return proxy
    if x['duration']>240:return f
    with ENCODER:
        if proxy.exists():return proxy
        tmp=folder/(uuid.uuid4().hex+'.tmp.mp4')
        try:
            ff(['-loglevel','error','-protocol_whitelist','file,pipe','-i',f,'-map','0:v:0','-map','0:a:0?','-vf','scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2,fps=24,setsar=1,format=yuv420p','-c:v','libx264','-crf','24','-preset','veryfast','-threads','3','-c:a','aac','-b:a','96k','-movflags','+faststart',tmp],limit=100)
            if digest(f)!=x['sha']:fail('原素材已变化，请重新扫描')
            if not proxy.exists():tmp.replace(proxy)
        finally:tmp.unlink(missing_ok=True)
        return proxy

@router.get('/asset/{key}')
def source(key:str):
    with db() as c:a=asset(c,key,False)
    return FileResponse(compatible(a),headers=HEAD)

SCENES={
'舞台灯光':('灯光变换','跟拍节奏','想看全景，又想抓住那束光',['灯一转，视线也拐了弯','刚看清舞台，光又换了方向','这束光的下一站在哪','目光跟着灯走了一圈','一明一暗，节奏就出来了']),
'现场全景':('镜头扫过现场','寻找焦点','远景和细节只能先看一个',['先看远处，还是先看眼前','把画面拉远一点试试','热闹原来有这么多层','镜头装得下，眼睛看得过来吗','角落也有自己的节拍']),
'开场前':('等开场','互相提醒','准备好了，却还要等一下',['已经准备好了，下一拍呢','开场前的几秒最漫长','再检查一遍，就差一个信号','刚要出发，又停了一下','安静的几秒也有节奏']),
'交接班':('交接提醒','同事配合','两边的节奏不太一样',['上一班的结尾，下一班的开头','先交接，再松口气','刚说慢一点，又到下一步','临走前，还要再确认一遍','接过来的不只是下一拍']),
'下班路上':('收尾离场','独自放松','人已离场，节奏还在',['脚步慢下来了，节拍还在','收尾以后，终于能慢一点','今天的最后一个镜头','回去的路上，安静了一会儿','散场后，耳边还留着一拍']),
'静物细节':('细节特写','观察者视角','小细节容易被忽略',['镜头靠近一点就看懂了','原来重点在这里','绕了一圈，还是它最抢眼','刚才有谁注意到了','细节藏在画面边上'])}
RECIPES={
'悬念':('猜猜看','下一秒，会先注意到哪里？','好奇','尾部停顿'),
'结果前置':('先看最后一眼','再回头看开头，感觉还一样吗？','惊喜','先看结果'),
'误会':('差点看错','换个角度，才发现刚才看早了。','错愕','慢起'),
'反转':('本以为就这样了','结果，最抢眼的留在了后面。','惊讶','后半切入'),
'轻吐槽':('眼睛有点忙','再看一遍，还是没跟上这一拍。','无奈','快切感'),
'松口气':('终于慢下来','这一刻，留一点空白也挺好。','放松','舒缓收尾')}
BANNED=r'微信|加微|vx号|私信|评论区|保底|保证|月入|日结|薪[资酬]|工资|待遇|招聘|岗位|人数|门店|亲历|亲身|入职|提成|[0-9０-９]{4,}'
class Plan(Model):
    asset:str=Field(max_length=24)
    story_id:str=Field('',max_length=40)
    person:str=Field('',max_length=40)
    person_revision:int=Field(0,ge=0)
    parent_sample:str=Field('',max_length=32)
    line:Literal['BGO','商K','小红书']
    scene:str=Field('',max_length=24)
    recipe:str=Field('',max_length=20)
    count:Literal[10,20]=10
    fact:str=Field('',max_length=90)
    approved:bool=False
    banned:str=Field('',max_length=100)
    seed:str=Field('',max_length=40)
    city:Literal['','深圳','广州']=''
    label:str=Field('',max_length=24)
    alias:str=Field('',max_length=8)
    height:str=Field('',max_length=3)
    reaction:str=Field('',max_length=24)
    reaction_role:str=Field('',max_length=24)
    reaction_action:str=Field('',max_length=24)
    reaction2:str=Field('',max_length=24)
    reaction2_role:str=Field('',max_length=24)
    reaction2_action:str=Field('',max_length=24)
    green:bool=False
    green2:bool=False
    transition:Literal['无','淡入','淡出']='无'
def safe_text(text,p):
    if re.search(BANNED,text,re.I) or any(w in text for w in re.split(r'[,，、\s]+',p.get('banned','')) if w):fail('文案含禁用词、联系方式或待核实的业务事实，请修改')
def mark(p):
    if (p.alias or p.height or p.city or p.fact) and not p.approved:fail('请先核对事实、城市或标记内容')
    if p.height and not re.fullmatch(r'[1-2]\d{2}',p.height):fail('身高请填已核实的三位厘米数')
    text=''
    if p.alias or p.height:
        from line_maker import labels
        text=labels(p.height,p.alias)[0]
    if text and p.label:fail('普通标记和资料标记只能选择一种')
    text=p.label or text
    if text and not 3<=sum(ch.isalnum() for ch in text)<=16:fail('单个普通文字标记需要 3 至 16 个有效字符')
    return text
def clip_options(duration):
    if duration<4:fail('视频不足 4 秒，请换一条完整片段')
    length=round(min(5.5,duration-.08),2) if duration>4.08 else 4.0
    rest=max(0,duration-length-.04)
    return [dict(start=v,length=length) for v in sorted(set(round(rest*f,2) for f in ([0,.5,1] if rest>=2 else [0,1] if rest>.1 else [0])))]
def build(p,a,seen,catalog=None):
    xhs=p.line=='小红书'
    if xhs and (a['kind']!='image' or a['group'] not in (2,4)):fail('小红书仅使用原素材单张静态图')
    if not xhs and (a['kind']!='video' or a['group']!=2):fail('抖音主体须从微信原素材中选择视频')
    tag=mark(p)
    safe_text(p.fact+tag,p.model_dump())
    if not xhs and (tag or p.city):fail('抖音故事不使用个人资料字段')
    scene='单图' if xhs else (p.scene or a['tags'].get('scene'))
    if not xhs and (scene not in SCENES or a['tags'].get('scene') and a['tags']['scene']!=scene):fail('场景与已标注画面不一致，请先核对素材标签')
    if not xhs:
        try:
            validate_plan(p.line,scene,p.reaction,p.reaction_role,p.reaction_action,p.reaction2,p.reaction2_role,p.reaction2_action)
            choices=make_choices(p.line,scene,p.reaction_role,p.reaction_action,p.reaction2_role if p.reaction2 else '',p.reaction2_action if p.reaction2 else '',p.recipe,p.count,seen,p.seed,catalog)
        except ValueError as exc:fail(str(exc))
        words=[v for v in re.split(r'[,，、\s]+',p.banned) if v]
        choices=[v for v in choices if not any(k in v['title']+v['body']+''.join(v['captions']) for k in words)]
        if not choices:fail('候选均含本次禁用词')
        return dict(choices=choices,clips=clip_options(a['duration']),tag=tag)
    rand=random.Random(p.seed if p.seed else '')
    if xhs:
        focus=['光影','构图','画面细节','画面层次','色彩']
        concepts=['留白','第一眼','慢慢看','换个角度']
        combos=[(u,v) for u in focus for v in concepts]
    else:
        recipes=[t['name'] for t in studio['templates'] if t['enabled']]
        if scene=='下班路上':recipes=['松口气','结果前置','反转','悬念']
        if scene=='开场前':recipes.remove('松口气')
        if p.recipe and p.recipe not in recipes:fail('配方与场景不匹配')
        combos=[(r,i) for r in ([p.recipe] if p.recipe else recipes) for i in range(5)]
    rand.shuffle(combos)
    # Keep all available combinations ahead of variants. Spread the last round behind fresh ideas.
    used=set(k for k in seen if isinstance(k,str))
    combos.sort(key=lambda cv:pack(cv) in used)
    if len(combos)<p.count:
        base=list(combos)
        for extra in range(1,4):
            more=list(base);rand.shuffle(more);combos.extend(more)
            if len(combos)>=p.count:break
    if combos and pack(combos[0]) in used and seen and pack(combos[0])==seen[0]:
        combos=combos[1:]+combos[:1]
    out=[]
    variants={}
    for j in range(p.count):
        r,i=combos[j%len(combos)]
        key=pack([r,i])
        n=variants.get(key,0)
        variants[key]=n+1
        if xhs:
            opener={'留白':'给画面留一点空白','第一眼':'第一眼会看到什么','慢慢看':'放慢一点看这张照片','换个角度':'从另一个角度看'}[i]
            captions=[opener+'，聊聊'+r,'这张照片里的'+r,'从'+r+'开始看这张照片']
            title=captions[1]+' · '+i
            body=p.fact or '这张照片里，最先吸引你的是哪一处'+r+'？'
            values=['单图',r,'观察视角','焦点选择','平静','无',i,'静态']
            tags=['照片记录',r]+([p.city] if p.city else [])
        else:
            cause,person,conflict,ideas=SCENES[scene]
            lead,end,mood,pace=RECIPES[r]
            opener=ideas[i]
            hooks={
                '悬念':['先不说答案','倒数三拍','猜得到结尾吗'],
                '反转':['没想到吧','先别急着下结论','再多看一秒'],
                '误会':['等等，看反了','原来没看清','刚才是不是眼花了'],
                '结果前置':['结尾先给你看','从最后一拍讲起','先看最亮的那一刻'],
                '轻吐槽':['眼睛跟不上了','这题有点难选','谁来帮忙看一眼'],
                '松口气':['先停一下','给自己几秒钟','把节奏放慢一点']}
            if n:lead=hooks[r][n-1]
            cause=ideas[i].rstrip('？')
            if p.line=='商K' and scene in ('舞台灯光','现场全景'):
                person='现场观察者'
                conflict=['先看近处还是远处','灯光和背景抢镜','跟不上空间的变化','一处亮色吸引了视线','热闹和安静的落差'][i]
            captions=[lead+'\n'+opener,opener+'\n'+lead,lead+'\n'+end.rstrip('。')]
            title=lead+'，'+opener
            body=opener+'。'+end+(' '+p.fact if p.fact else '')
            values=[scene,cause,person,conflict,mood,'不叠加',r,pace]
            tags=[scene,'光影记录' if p.line=='BGO' else '氛围片段']
        if not xhs and p.line=='商K':
            title=opener+'｜'+lead
            body=lead+'。'+end+(' '+p.fact if p.fact else '')
            captions=[captions[1],captions[0],captions[2]]
        if any(w in title+body+''.join(captions+tags) for w in re.split(r'[,，、\s]+',p.banned) if w):continue
        out.append(dict(key=pack([r,i]),recent=pack([r,i]) in seen,title=title,body=body,hashtags=tags,captions=captions,variables=dict(zip(['场景','事件','关系','冲突','情绪','反应','配方','节奏'],values))))
    if not out:fail('当前条件未找到可用方向，请调整场景或禁用词')
    return dict(choices=out,clips=[] if xhs else clip_options(a['duration']),tag=tag)
@router.post('/ideas')
def ideas(p:Plan):
    with exclusive(),db() as c:
        import studio_v9 as plus
        a=asset(c,p.asset)
        plus.validate_sources(c,p.model_dump(),a)
        catalog=plus.pool(c,p) if p.line!='小红书' else None
        if p.parent_sample:one(c,'select info from samples where id=?',p.parent_sample)
        if p.line!='小红书':
            for ref in (p.reaction,p.reaction2):
                if not ref:continue
                reaction=asset(c,ref)
                if reaction['group'] not in (1,3) or reaction['kind'] not in ('gif','video'):fail('反应素材类型不符')
        if not p.scene and p.line!='小红书':p.scene=a['tags'].get('scene','')
        forced=bool(p.seed)
        if not p.seed:p.seed=uuid.uuid4().hex[:12]
        seen=[]
        if forced and p.line=='小红书' and not p.person:
            hit=c.execute("select info from batches where json_extract(info,'$.plan.seed')=? and json_extract(info,'$.sha')=? order by rowid desc",(p.seed,a['sha']))
            for (raw,) in hit:
                previous=json.loads(raw)
                if previous['plan']==p.model_dump():return previous
        for row in c.execute('select info from batches order by rowid desc limit 50'):
            prev=json.loads(row[0])
            if prev['sha']==a['sha'] and prev['plan']['line']==p.line and prev['plan']['scene']==p.scene:
                if forced and p.line=='小红书' and not p.person and p.model_dump()==prev['plan']:return prev
                if not seen:seen=[x['key'] for x in prev['choices']]
        if forced:seen=[]
        if not forced and catalog:
            days=plus.get(c,'policy').get('current',{}).get('days',7)
            for raw, in c.execute('select info from samples order by rowid desc limit 100'):
                previous=json.loads(raw)
                if previous['sources']['主体']['sha']==a['sha'] and (datetime.datetime.fromisoformat(now())-datetime.datetime.fromisoformat(previous['created'])).total_seconds()<days*86400:
                    seen.append(previous['idea']['key'])
            seen=list(dict.fromkeys(seen))
        batch=dict(id=uuid.uuid4().hex,version=VER,plan=p.model_dump(),sha=a['sha'],seen=seen,created=now(),**build(p,a,seen,catalog))
        if p.line!='小红书':
            trim=plus.get(c,'clip').get(a['sha'],{})
            begin=trim.get('start',0)
            if begin or trim.get('end'):
                end=trim.get('end') or a['duration']
                if end-begin<3.99999:fail('当前主体可用片段不足 4 秒，请更换底图或核对台账')
                batch['clips']=[dict(start=round(x['start']+begin,3),length=x['length']) for x in clip_options(round(end-begin,3))]
        c.execute('insert into batches values(?,?,?)',(batch['id'],batch['created'],pack(batch)))
        return batch

class Cut(Model):
    batch:str=Field(max_length=32)
    choice:int=Field(ge=0,le=19)
    line:int=Field(ge=0,le=2)
    title:str=Field(min_length=1,max_length=60)
    body:str=Field(min_length=1,max_length=600)
    caption:str=Field(min_length=1,max_length=42)
    why:str=Field('',max_length=120)
    start:float=Field(0,ge=0,le=86400)
    length:float=Field(5,ge=4,le=7)
    reaction:str=Field('',max_length=24)
    reaction_role:str=Field('',max_length=24)
    reaction_action:str=Field('',max_length=24)
    reaction2:str=Field('',max_length=24)
    reaction2_role:str=Field('',max_length=24)
    reaction2_action:str=Field('',max_length=24)
    green:bool=False
    green2:bool=False
    side:Literal['左','右']='右'
    side2:Literal['左','右']='左'
    reaction_at:float=Field(1,ge=0,le=7)
    transition:Literal['无','淡入','淡出']='无'
    position:Literal['上','下']='下'
    original:int=Field(0,ge=0,le=100)
    music:str=Field('',max_length=24)
    music_level:int=Field(20,ge=0,le=100)
    sound:str=Field('',max_length=24)
    sound_level:int=Field(30,ge=0,le=100)
    react_level:int|None=Field(None,ge=0,le=100)
    react2_level:int|None=Field(None,ge=0,le=100)
    at2:float|None=Field(None,ge=0,le=7)
    scale:int=Field(200,ge=128,le=228)
    x:float=Field(.68,ge=.03,le=.97)
    y:float=Field(.30,ge=.03,le=.97)
    parent:str=Field('',max_length=32)
def draw_caption(text):
    lines=text.splitlines()
    if len(lines)==1 and len(text)>16:
        cut=min(16,(len(text)+1)//2)
        lines=[text[:cut],text[cut:]]
    if len(lines)>2 or any(len(l)>16 or not l.strip() for l in lines):fail('字幕最多两行，每行最多 16 字，请手动换行')
    return lines
def movie(folder,media,c):
    a=media['主体']
    args=['-loglevel','error','-ss',c.start,'-protocol_whitelist','file,pipe','-i',path_for(a['rel'])]
    idx={'主体':0}
    ends={1:c.length,2:c.length}
    for role in ('反应','反应2','音乐','音效'):
        if role not in media:continue
        idx[role]=len(idx)
        window=media[role].get('window')
        if window:
            left,right=window
            args+=['-ss',left,'-t',round(right-left,4)]
            if role in ('反应','反应2'):
                pos=1 if role=='反应' else 2
                ends[pos]=min(c.length,(c.reaction_at if pos==1 else c.at2)+(right-left))
        elif role in ('反应','反应2','音乐'):args+=['-stream_loop','-1']
        args+=['-protocol_whitelist','file,pipe','-i',path_for(media[role]['rel'])]
    filters=['[0:v]setpts=PTS-STARTPTS,fps=25,split=2[bg][main]',
             '[bg]scale=540:960:force_original_aspect_ratio=increase,crop=540:960,gblur=sigma=18,eq=brightness=-0.26[back]',
             '[main]scale=540:960:force_original_aspect_ratio=decrease:force_divisible_by=2[fg]',
             '[back][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1[full]']
    v='full'
    for number,role,ref,side,green in ((1,'反应',c.reaction,c.side,c.green),(2,'反应2',c.reaction2,c.side2,c.green2)):
        if not ref:continue
        at=c.at2 if number==2 and c.at2 is not None else c.reaction_at
        if at>c.length-.5:fail('反应出现时间需在结束前至少半秒')
        key=',chromakey=0x00FF00:0.18:0.08' if green else ''
        source='[%d:v]'%idx[role]
        target='plus%d'%number
        filters+=[source+'setpts=PTS-STARTPTS,fps=25,scale=%d:212:force_original_aspect_ratio=decrease,format=yuva420p'%c.scale+key+'[rx%d]'%number,
                  '[rx%d]setpts=PTS+%.3f/TB[react%d]'%(number,at,number),
                  '['+v+'][react%d]'%number+"overlay="+('26' if side=='左' else 'W-w-26')+":118:enable='between(t,%.3f,%.3f)':eof_action=pass["% (at,ends[number])+target+']']
        v=target
    layer=[]
    for number,role,side in ((1,c.reaction_role,c.side),(2,c.reaction2_role,c.side2)):
        if not role or (number==2 and not c.reaction2):continue
        label=role.split('（')[0] if role.startswith('我（') else role
        (folder/('role%d.txt'%number)).write_text(label+'：',encoding='utf8')
        layer.append("drawtext=fontfile=font.ttf:textfile=role%d.txt:expansion=none:fontsize=25:fontcolor=0xFFE39F:borderw=2:bordercolor=black@0.75:box=1:boxcolor=black@0.5:boxborderw=6:x=%d:y=348:enable='between(t,%.3f,%.3f)'"%(number,32 if side=='左' else 540-24-c.scale,c.at2 if number==2 and c.at2 is not None else c.reaction_at,ends[number]))
    if c.transition=='淡入':layer+=['fade=t=in:st=0:d=0.35']
    if c.transition=='淡出':layer+=['fade=t=out:st=%.3f:d=0.38'%(c.length-.38)]
    for i,line in enumerate(draw_caption(c.caption)):
        (folder/f'line{i}.txt').write_text(line,encoding='utf8')
        layer.append("drawtext=fontfile=font.ttf:textfile=line%d.txt:expansion=none:fontsize=26:fontcolor=%s:borderw=2:bordercolor=black@0.75:box=1:boxcolor=black@0.5:boxborderw=8:x=(w-tw)/2:y=%d"%(i,'0xFFE39F' if not i else 'white',(420 if c.position=='上' else 658)+i*49))
    filters+=['['+v+']'+','.join(layer)+',format=yuv420p[out]']
    sounds=[]
    for role,volume in (('主体',c.original),('反应',c.react_level),('反应2',c.react2_level),('音乐',c.music_level),('音效',c.sound_level)):
        if role in idx and volume and media[role]['audio']:
            name='[a%d]'%idx[role]
            filters.append('[%d:a:0]aresample=44100,asetpts=PTS-STARTPTS,volume=%.3f'%(idx[role],volume/100)+(',adelay=%d:all=1'%int((c.at2 if role=='反应2' else c.reaction_at)*1000) if role in ('反应','反应2','音效') else '')+',apad,atrim=duration=%.3f'%c.length+name)
            sounds.append(name)
    if sounds:filters+=[''.join(sounds)+'amix=inputs=%d:duration=longest:normalize=0,alimiter=limit=0.92[aout]'%len(sounds)]
    else:filters+=['anullsrc=r=44100:cl=stereo,atrim=duration=%.3f[aout]'%c.length]
    font=Path(os.environ['SystemRoot'])/'Fonts'/'simhei.ttf'
    if not font.is_file():fail('找不到本机黑体字幕字体')
    shutil.copyfile(font,folder/'font.ttf')
    try:
        ff(args+['-filter_complex_threads','2','-filter_complex',';'.join(filters),'-map','[out]','-map','[aout]','-t',c.length,'-c:v','libx264','-preset','veryfast','-crf','19','-threads',3,'-c:a','aac','-b:a','128k','-movflags','+faststart','preview.mp4'],folder,80)
        result=probe(folder/'preview.mp4')
        if (result['w'],result['h'])!=(540,960) or abs(result['duration']-c.length)>.16:fail('合成时长或画幅异常，请调整入点')
        for i,ratio in enumerate((.08,.5,.92)):
            ff(['-loglevel','error','-ss',round(c.length*ratio,3),'-i','preview.mp4','-frames:v','1','-vf','scale=216:384',f'k{i}.jpg'],folder)
            if not (folder/f'k{i}.jpg').is_file():fail('关键帧生成失败，请换用完整片段')
        import studio_v9 as plus
        result.update(tracks=len(sounds),mean_db=plus.level(folder/'preview.mp4'))
        return result
    finally:(folder/'font.ttf').unlink(missing_ok=True)
def report(c,z):
    import studio_v9
    return studio_v9.report(c,z)

@router.post('/render')
def render(edit:Cut):
    with exclusive(),db() as c:
        batch=one(c,'select info from batches where id=?',edit.batch)
        p=batch['plan'];xhs=p['line']=='小红书'
        if edit.choice>=len(batch['choices']):fail('请重新选择故事方向')
        idea=batch['choices'][edit.choice]
        safe_text(edit.title+edit.body+edit.caption,p)
        if not xhs:
            try:
                validate_plan(p['line'],p['scene'],p.get('reaction',''),p.get('reaction_role',''),p.get('reaction_action',''),p.get('reaction2',''),p.get('reaction2_role',''),p.get('reaction2_action',''))
                validate_edit(p['line'],edit.title,edit.body,edit.caption)
            except ValueError as exc:fail(str(exc))
            for key in ('reaction','reaction_role','reaction_action','reaction2','reaction2_role','reaction2_action','transition'):
                if getattr(edit,key)!=p.get(key,'' if key!='transition' else '无'):fail('反应素材、角色、动作或转场已在生成文案前锁定，请返回上一步修改')
        a=asset(c,p['asset'])
        if a['sha']!=batch['sha'] or (not xhs and a['tags'].get('scene') and a['tags']['scene']!=p['scene']):fail('原素材或标签已变化，请重选故事')
        import studio_v9 as plus
        plus.validate_sources(c,p,a)
        if not xhs:
            plus.validate_copy('douyin',edit.title,edit.body,idea.get('hashtags') or [])
            if not any(t['story_id']==idea['key'] for t in plus.available(c)):fail('关联模板或故事已停用，请先重选故事')
        if not xhs and plus.get(c,'selection').get(idea['key'],{}).get('status')=='淘汰':fail('该选题已被淘汰，请重新选题')
        if edit.react_level is None:edit.react_level=edit.sound_level
        if edit.react2_level is None:edit.react2_level=edit.sound_level
        if edit.at2 is None:edit.at2=edit.reaction_at
        if edit.reaction2 and edit.side==edit.side2:fail('双角色请分置左右两侧')
        if not edit.parent:edit.parent=p.get('parent_sample','')
        if edit.parent:one(c,'select info from samples where id=?',edit.parent)
        media={'主体':a}
        if xhs and any([edit.reaction,edit.reaction2,edit.music,edit.sound,edit.original]):fail('单图样品不合成视频或音轨')
        if not xhs:
            trim=plus.get(c,'clip').get(a['sha'],{})
            if edit.start<trim.get('start',0) or edit.start+edit.length>(trim.get('end') or a['duration'])+.005:fail('超出台账标注的可用片段，请调整时间')
        if not xhs and edit.start+edit.length>a['duration']+.005:fail('片段越过原片结尾，请缩短或调整入点')
        if edit.original and not a['audio']:fail('原视频没有音轨')
        for role,ref in [('反应',edit.reaction),('反应2',edit.reaction2),('音乐',edit.music),('音效',edit.sound)]:
            if not ref:continue
            f=asset(c,ref)
            if role in ('反应','反应2') and (f['group'] not in (1,3) or f['kind'] not in ('gif','video')):fail('反应素材类型不符')
            if role not in ('反应','反应2') and not f['audio']:fail('所选素材无音轨')
            tag=plus.get(c,'clip').get(f['sha'],{})
            if tag.get('usage') in ('停用','商K' if p['line']=='BGO' else 'BGO'):fail('辅助素材已停用或业务线不匹配')
            if tag.get('start') or tag.get('end'):
                f=dict(f,window=[tag.get('start') or 0,tag.get('end') or f['duration']])
                if f['window'][1]-f['window'][0]<.1:fail('辅助素材可用片段不足 0.1 秒，请核对台账')
            if role=='音效' and edit.reaction_at>=edit.length:fail('音效入点超出片段')
            media[role]=f
        sound=[(media[k]['sha'],vol) for k,vol in [('主体',edit.original),('反应',edit.sound_level),('反应2',edit.sound_level),('音乐',edit.music_level),('音效',edit.sound_level)] if k in media and vol]
        ident=uuid.uuid4().hex
        folder=WORK/'samples'/ident
        folder.mkdir(exist_ok=False,parents=True)
        try:
            if xhs:
                name='photo'+Path(a['rel']).suffix.lower()
                shutil.copyfile(path_for(a['rel']),folder/name)
                if digest(folder/name)!=a['sha']:fail('图片已变动')
                metadata=dict(w=a['w'],h=a['h'])
            else:
                name='preview.mp4'
                metadata=movie(folder,media,edit)
            z=dict(id=ident,created=now(),version=VER,plan=p,idea=idea,edit=edit.model_dump(),sources=media,still=xhs,sound=[list(i) for i in sound],tag=batch['tag'],output=name,sha=digest(folder/name),meta=metadata,usage='内部试样，未发布',seed_context=batch.get('seen',[]),candidates=batch['choices'],suggested_clips=batch['clips'])
            if edit.reaction:z['idea']['variables']['反应素材']=media['反应']['rel']
            if edit.reaction2:z['idea']['variables']['反应素材2']=media['反应2']['rel']
            z['sound']=plus.audio(z)
            z['parent_version']=batch.get('version','')
            z['live_tracks']=len(z['sound'])
            z['report']=report(c,z)
            (folder/'record.json').write_text(json.dumps(z,ensure_ascii=False,indent=2),encoding='utf8')
            c.execute('insert into samples(id,info) values(?,?)',(ident,pack(z)))
            return dict(**z,frozen='',metrics={})
        except Exception:
            # Only discard our incomplete, randomly named render directory.
            if folder.resolve().parent==(WORK/'samples').resolve() and folder.name==ident:shutil.rmtree(folder,ignore_errors=True)
            raise
@router.get('/file/{key}/{part}')
def output(key:str,part:Literal['preview','k0','k1','k2','record']):
    with db() as c:z=one(c,'select info from samples where id=?',key)
    folder=WORK/'samples'/z['id']
    if part=='record':return FileResponse(folder/'record.json',filename=key+'.json',headers=HEAD)
    name=z['output'] if part=='preview' else part+'.jpg'
    if not (folder/name).is_file():fail('样品文件已移走')
    return FileResponse(folder/name,headers=HEAD)
@router.get('/batch/{key}')
def batch(key:str):
    with db() as c:return one(c,'select info from batches where id=?',key)
class Decision(Model):
    reason:str=Field(min_length=2,max_length=150)
@router.post('/freeze/{key}')
def freeze(key:str,body:Decision):
    with exclusive(),db() as c:
        z=one(c,'select info from samples where id=?',key)
        f=WORK/'samples'/key/z['output']
        if not f.is_file() or digest(f)!=z['sha']:fail('样品指纹已变更，请重新生成')
        import studio_v9 as plus
        plus.allowed(c,z)
        z.update(decision=body.reason,report=report(c,z))
        stamp=now()
        if c.execute("update samples set info=?,frozen=? where id=? and frozen=''",(pack(z),stamp,key)).rowcount!=1:fail('该样品已锁定')
        frozen=dict(**z,frozen=stamp)
        temp=f.with_name('locked.tmp');temp.write_text(json.dumps(frozen,ensure_ascii=False,indent=2),encoding='utf8')
        temp.replace(f.with_name('record.json'))
        return frozen
class Metrics(Model):
    views:int|None=Field(None,ge=0,le=10000000000)
    visits:int|None=Field(None,ge=0,le=10000000000)
    contacts:int|None=Field(None,ge=0,le=10000000000)
    note:str=Field('',max_length=160)
@router.post('/metrics/{key}')
def metrics(key:str,data:Metrics):
    with exclusive(),db() as c:
        item=dict(**data.model_dump(),updated=now(),source='人工登记')
        if c.execute('update samples set metrics=? where id=?',(pack(item),key)).rowcount!=1:fail('样品不存在')
        return item
