"""Local media catalogue. A folder owns each background, references never copy media."""
import sqlite3,os,hashlib,re,threading,concurrent.futures,json,time
from contextlib import contextmanager
from pathlib import Path
from PIL import Image
import story_api as a
from story_api import pack,fail,now
ROOT=a.ROOT
STORE=a.HOME/'data/line17'
BASE=ROOT/'06_板块底图'
WORK=ROOT/'07_解压工作区'
AUX=ROOT/'08_动态与声音'
OUT=ROOT/'09_流水线输出'
SOURCE=Path(r'D:\霖哥内容工厂素材库')
FIXED={
    'BGO/抖音':SOURCE/'1抖音酒吧BGO底素材',
    '商务KTV/抖音':SOURCE/'2抖音商务ktv包房底素材',
    'BGO/小红书':SOURCE/'3小红书原素材',
    '商务KTV/小红书':SOURCE/'3小红书原素材',
}
GREEN=SOURCE/'供给抖音通用绿幕素材'
PET_SOURCE=SOURCE/'动态绿幕带音效宠物素材'
MIX_SOURCE=SOURCE/'动态绿幕带音效混素材'
COPY={
    'BGO':SOURCE/'4抖音BGO话术库文案',
    '商务KTV':SOURCE/'5抖音商务商务ktv话术文案',
}
EMOTIONS=('笑-憋笑-吃瓜','哭-委屈-难受','无语-呆滞-破防','手舞足蹈')
EMOTION_PREFIX={'笑-憋笑-吃瓜':'1','哭-委屈-难受':'2 ','无语-呆滞-破防':'3','手舞足蹈':'4'}
def emotion_folders():
    result={}
    if GREEN.is_dir():
        for emotion in EMOTIONS:
            expected=EMOTION_PREFIX[emotion]+emotion
            found=next((p for p in GREEN.iterdir() if p.is_dir() and p.name.strip()==expected),None)
            if found is not None:result[emotion]=found
    return result
EMOTION_DIRS=emotion_folders()
PLAT={'dy':'抖音','xhs':'小红书'}
KINDS={'.gif':'动图','.jpg':'图片','.jpeg':'图片','.webp':'图片','.png':'图片','.mp4':'视频','.mov':'视频','.m4v':'视频','.mkv':'视频','.webm':'视频','.wav':'音频','.mp3':'音频','.m4a':'音频','.aac':'音频','.flac':'音频','.ogg':'音频','.heic':'待转换','.zip':'压缩包','.rar':'压缩包','.7z':'压缩包','.livp':'实况包'}
def safe(p):
    allowed=p.is_relative_to(ROOT) or p.is_relative_to(OUT) or any(p.is_relative_to(x) for x in set(FIXED.values())|set(COPY.values())|{GREEN})
    return allowed and p.resolve()==p and not p.is_symlink() and not p.is_junction()
def boards():
    return [x for x in ('BGO','商务KTV') if FIXED[x+'/抖音'].is_dir() and safe(FIXED[x+'/抖音'])]
def folder(board,plat):
    scope=board+'/'+PLAT.get(plat,'')
    if scope not in FIXED:fail('业务板块或平台无效')
    p=FIXED[scope]
    if not p.is_dir() or not safe(p):fail('固定底图目录无效')
    return p
@contextmanager
def db():
    STORE.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(STORE/'desk.db',timeout=12)
    c.row_factory=sqlite3.Row
    try:
        with c:yield c
    finally:c.close()
def init():
    with db() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS assets(id text primary key,path text unique,sha text,kind text,role text,scope text,stat text,info text);
        CREATE INDEX IF NOT EXISTS by_role on assets(role,scope);
        CREATE INDEX IF NOT EXISTS by_sha on assets(sha);
        CREATE TABLE IF NOT EXISTS tasks(id text primary key, batch text, rev int, status text, info text);
        CREATE TABLE IF NOT EXISTS events(id text, ts text, action text, info text);
        CREATE TABLE IF NOT EXISTS meta(key text primary key, info text);
        CREATE TABLE IF NOT EXISTS marks(id text primary key, info text);""")
def meta(c,key,otherwise=None):
    row=c.execute('select info from meta where key=?',(key,)).fetchone()
    return json.loads(row[0]) if row else otherwise
def setmeta(c,k,v):c.execute('insert or replace into meta values(?,?)',(k,pack(v)))
def legacy():
    with sqlite3.connect((a.WORK/'index.db').as_uri()+'?mode=ro',uri=True) as c:
        return {k:json.loads(t) for k,t in c.execute('select sha,info from tags')}
def identify(p):
    return hashlib.sha256(str(p).encode()).hexdigest()[:24]
def stat(p):
    st=p.stat()
    return str(st.st_size)+'/'+str(st.st_mtime_ns)
def info(p):
    kind=KINDS[p.suffix.lower()]
    z=dict(id=identify(p),path=str(p),kind=kind,stat=stat(p),name=p.name,sha=a.digest(p),duration=0,audio=False,w=0,h=0)
    try:
        if kind in ('音频','视频'):
            z.update(a.probe(p))
            if not z['duration'] or not(z['audio'] if kind=='音频' else z['w']):z['kind']='待转换'
        if kind in ('动图','图片'):
            with Image.open(p) as im:
                z.update(w=im.width,h=im.height)
                if im.format=='GIF':
                    z['kind']='动图'
                    if p.stat().st_size<40000000:
                        data=p.read_bytes()
                        z['duration']=round(sum(max(.02,int.from_bytes(t,'little')*.01) for t in re.findall(b'\x21\xf9\x04.(..).\x00',data,re.S)),3)
    except Exception:z['kind']='待转换'
    return z
def role(p,k):
    if k in ['压缩包','实况包','待转换']:return k,''
    for emotion,root in EMOTION_DIRS.items():
        if p.is_relative_to(root):return ('绿幕' if k=='视频' else '待分配'),emotion if k=='视频' else ''
    for scope,root in FIXED.items():
        if p.is_relative_to(root):
            if scope.endswith('/抖音') and k in ('图片','动图','视频'):return '底图',scope
            if scope.endswith('/小红书') and k=='图片':return '底图',scope
            return '待分配',''
    if p.is_relative_to(PET_SOURCE) or p.is_relative_to(MIX_SOURCE):return '绿幕来源',''
    key=p.relative_to(ROOT).parts
    if p.is_relative_to(BASE):
        if len(key)>3 and key[2] in PLAT.values() and k in ('图片','视频'):return '底图',key[1]+'/'+key[2]
        return '待分配',''
    if p.is_relative_to(AUX) and len(key)>2:
        return {'动态图':'动图'}.get(key[1],key[1]),''
    if key[0] in a.PATHS[1::2] or key[0]=='解压包测试' or '实况照片' in key:return '待分配',''
    if k=='音频':return '音效',''
    if '转场' in ''.join(key[3:-1] if p.is_relative_to(WORK) else key[:-1]) and k=='视频':return '转场',''
    if '搞笑对话素材' in key or '搞笑朋友圈素材' in key:return '片段候选',''
    if k=='图片':return ('贴纸' if p.is_relative_to(WORK) else '待分类'),''
    if k=='动图':return '动图',''
    return '表情',''
def row(c,key,check=True):
    r=c.execute('select info from assets where id=?',(key,)).fetchone()
    if not r:fail('索引缺少所选素材，请重新扫描')
    z=json.loads(r[0]);p=Path(z['path'])
    if not safe(p) or not p.is_file() or stat(p)!=z['stat'] or check and a.digest(p)!=z['sha']:fail('素材已移动或被替换，请重新扫描并复核')
    if z.get('ref'):
        f=Path(z['ref'])
        if not safe(f) or not f.is_file() or json.loads(f.read_text('utf8'))!={'id':key,'sha':z['sha']}:fail('底图引用已变化')
    return z
def inferred_tags(p):
    name=str(p).lower()
    pairs={'跳舞':'跳舞 欢快','鼓掌':'鼓掌 欣喜','笑':'鼓掌 欣喜','吃惊':'惊讶 意外','惊讶':'惊讶 意外','问号':'惊讶 疑惑','手机':'看手机 疑惑','等待':'等待 紧张','寻找':'寻找 着急','偷笑':'探头 好奇','摊手':'等待 无奈','点头':'点头 认同','忙碌':'忙碌 着急','松口气':'松口气 放松'}
    return ' '.join(v for k,v in pairs.items() if k in name)
lock=threading.Lock()
state={'running':False,'done':0,'total':0,'error':''}
def scan():
    if not lock.acquire(False):return
    state.update(running=True,done=0,total=0,error='')
    try:
        init()
        with db() as c:
            cache={k:json.loads(t) for k,t in c.execute('select path,info from assets')}
            wb=meta(c,'wb',{})
            marks={k:json.loads(t) for k,t in c.execute('select id,info from marks')}
        tags=legacy()
        paths=[];refs=[];walked=set()
        for source in [ROOT,*set(FIXED.values()),GREEN]:
            if not source.is_dir() or not safe(source):continue
            for root,dirs,files in os.walk(source):
                par=Path(root)
                dirs[:]=[v for v in dirs if par/v!=OUT and safe(par/v) and not v.startswith('.')]
                for file in files:
                    p=par/file
                    if p in walked:continue
                    walked.add(p)
                    if file.endswith('.ref.json') and p.is_relative_to(BASE) and safe(p):refs.append(p)
                    elif p.suffix.lower() in KINDS and safe(p):paths.append(p)
        state.update(total=len(paths))
        def read(p):
            prior=cache.get(str(p))
            if prior and prior['stat']==stat(p):z={k:prior[k] for k in ('id','path','stat','sha','duration','audio','kind','w','h','name')}
            else:z=info(p)
            use,scope=role(p,z['kind'])
            t=tags.get(z['sha'],{});r=wb.get('files',{}).get(z['id'],{})
            if r.get('sha')!=z['sha']:r={}
            custom=marks.get(z['id'],{})
            if custom.get('sha')!=z['sha']:custom={}
            default_tags=' '.join([scope if use=='绿幕' else '',t.get('scene',''),t.get('mood',''),inferred_tags(p)]).strip()
            z.update(role=use,scope=scope,tags=custom.get('tags') or r.get('tags') or default_tags,rights=custom.get('rights') or r.get('rights') or t.get('rights','仅内部' if use=='绿幕' else '待核对'),proof=custom.get('proof',''),usage=custom.get('usage',''),checked=bool(custom.get('checked') if custom else r.get('checked')),labelRev=custom.get('labelRev',0),quality=custom.get('quality',''),review=custom.get('review') or r.get('note',''),fixed=any(p.is_relative_to(x) for x in set(FIXED.values())|{GREEN}))
            return z
        items={}
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for z in pool.map(read,paths):
                items[z['id']]=z
                state['done']+=1
                if not state['done']%1000:print('media',state['done'],flush=True)
        inherited=collections.defaultdict(set)
        for x in items.values():
            for tag in x.get('tags','').split():
                if tag:inherited[x['sha']].add(tag)
        for x in items.values():
            if not x.get('tags') and inherited[x['sha']]:x['tags']=' '.join(sorted(inherited[x['sha']]))
        invalid=[]
        for f in refs:
            try:
                data=json.loads(f.read_text('utf8'));x=items[data['id']]
                if x['role']!='待分配' or x['sha']!=data['sha'] or x['kind'] not in ('视频','图片') or f.parent.parent.parent!=BASE or f.parent.name not in PLAT.values():raise ValueError()
                x.update(role='底图',scope=f.parent.parent.name+'/'+f.parent.name,ref=str(f))
            except Exception:invalid.append(f.name)
        cross=collections.defaultdict(set)
        for x in items.values():
            if x['scope']:cross[x['sha']].add(x['scope'].split('/')[0])
        for x in items.values():
            if len(cross[x['sha']])>1:x.update(role='跨板块冲突',scope='')
        with db() as c:
            c.execute('delete from assets')
            c.executemany('insert into assets values(?,?,?,?,?,?,?,?)',[(x['id'],x['path'],x['sha'],x['kind'],x['role'],x['scope'],x['stat'],pack(x)) for x in items.values()])
            setmeta(c,'scan',dict(total=len(items),at=now(),invalid=invalid))
        return len(items)
    except Exception as err:
        state['error']=str(err)[:180];raise
    finally:
        state['running']=False;lock.release()
import collections
