"""F26. Frozen media, native tag and U2 evidence checks. No device IO."""
from pathlib import Path
from contextlib import closing
from functools import lru_cache
import hashlib, json, re, sqlite3, subprocess, io
from PIL import Image
from story_api import FF,fail,probe,ff
def key(s):
    from frame_checks import norm
    return norm(s)
def tags(s):
    values=s.get('image_tags') or []
    if not values:return []
    if not isinstance(values,list) or len(values)>2 or s.get('platform')!='xhs' or len(s['material_ids'])!=1:
        fail('单图最多两个小红书普通文字标记')
    seen=set()
    for t in values:
        if not isinstance(t,dict) or t.get('kind','text')!='text' or t.get('target') or t.get('material_id')!=s['material_ids'][0]:
            fail('标记类型或图片不匹配')
        txt=t.get('text','');k=key(txt)
        if not isinstance(txt,str) or not 3<=len(k)<=16 or k in seen or len(txt)>32 or re.search(r'[@#\r\n\x00]',txt):
            fail('标记须为 3 至 16 个有效字符，不能重复或包含链接指令')
        if any(not isinstance(t.get(axis),(int,float)) or not .03<=t[axis]<=.97 for axis in ('x','y')):fail('标记坐标超出范围')
        seen.add(k)
    return values
def fingerprint(path,kind,platform):
    f=Path(path)
    video=kind=='video'
    if kind not in ('image','video') or not f.is_file() or f.resolve()!=f or not 0<f.stat().st_size<=(15 if video else 8)*1024**2:
        fail('素材丢失、路径异常或过大。单图限 8 MB，视频限 15 MB')
    sha=hashlib.sha256(f.read_bytes()).hexdigest()
    if not video:
        if f.suffix.lower() not in ('.jpg','.jpeg','.png','.webp'):fail('图片格式不支持')
        return dict(media_sha256=sha,media_kind='image')
    if platform!='douyin' or f.suffix.lower()!='.mp4':fail('视频仅可使用抖音竖版 MP4')
    seconds=inspect(str(f),sha)
    return dict(media_sha256=sha,media_kind='video',video_seconds=seconds)
@lru_cache(12)
def inspect(path,sha):
    f=Path(path)
    with f.open('rb') as stream:
        if stream.read(12)[4:8]!=b'ftyp':fail('MP4 文件头异常')
    info=probe(f)
    if not (0<info['w']<info['h']<=3840 and 1<=info['duration']<=60 and info['audio']):fail('仅支持 1–60 秒、有声、竖版短视频')
    log=ff(['-xerror','-protocol_whitelist','file,pipe','-i',f,'-map','0:v:0','-map','0:a:0','-f','null','-'],limit=35)
    if 'Video: h264' not in log or 'Audio: aac' not in log:fail('视频须为 H.264 和 AAC')
    cover(path,sha)
    if hashlib.sha256(f.read_bytes()).hexdigest()!=sha:fail('视频在核对期间变化')
    return info['duration']
@lru_cache(12)
def cover(path,sha):
    raw=subprocess.run([str(FF),'-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',path,'-frames:v','1','-vf','scale=270:-2','-f','image2pipe','-vcodec','png','-'],timeout=15,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if raw.returncode or not raw.stdout:fail('无法提取视频首帧')
    return Image.open(io.BytesIO(raw.stdout)).convert('RGB')
def album_duration(rows,match,seconds):
    # A matching picture alone could also be a still. Require the time badge of this cell.
    _,x,y=match
    badges=[]
    for z in rows:
        if not (.002<z.get('cx',z['x'])<x*2 and y-.015<z['y']<y+.112):continue
        m=re.fullmatch(r'(\d{1,2})[:：]([0-5]\d)',str(z['text']).strip())
        if m:badges.append(60*int(m[1])+int(m[2]))
    return len(badges)==1 and abs(badges[0]-seconds)<1.01
def proof(job,data):
    try:
        j=dict(job);snap=json.loads(j['snapshot_json'])
        if (j['mode']!='live' or j['visibility']!='private' or j['publish_attempted']!=1 or snap.get('prepare_only') is not False or
            not j['verification_id'] or j['platform']!=snap['platform'] or not j['version_id'] or not j['started_at']):return False
        root=Path(data)
        with closing(sqlite3.connect((root/'app.db').as_uri()+'?mode=ro',uri=True,timeout=3)) as c:
            row=c.execute("""select digest from hid_u2_verify where id=? and device_id=? and platform=? and state='verified'
             and expected='private' and actual='private' and coalesce(draft_id,0)=0 and julianday(started)>=julianday(?)-1./86400
             and julianday(finished) between julianday(started) and julianday(started)+220./86400""",
             (j['verification_id'],j['device_id'],j['platform'],j['started_at'])).fetchone()
        if not row or not re.fullmatch('[0-9a-f]{64}',row[0] or ''):return False
        folder=root/'u2_proofs'
        pair=json.loads((folder/('check-'+str(int(j['verification_id']))+'.json')).read_text('utf8'))
        if pair['second']!=row[0] or not re.fullmatch('[0-9a-f]{64}',pair['first']):return False
        for name in (pair['first'],pair['second']):
            p=folder/(name+'.jpg')
            if p.resolve()!=p or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=name:return False
        for field,txt in [('author',j['author']),('title',snap['title'])]:
            if pair[field]!=hashlib.sha256(key(txt).encode()).hexdigest():return False
        a,b=pair['stamps']
        if not .7<=b-a<=10:return False
        with closing(sqlite3.connect((root/'publish_ext.db').as_uri()+'?mode=ro',uri=True,timeout=3)) as pub:
            ref=pub.execute("select executor_ref from publish_attempts where job_id=?",(j['job_id'],)).fetchone()
        if not ref or ref[0]!='command:'+str(pair['command']):return False
        with closing(sqlite3.connect((root/'app.db').as_uri()+'?mode=ro',uri=True,timeout=3)) as c:
            return c.execute('''select 1 from commands k join hid_u2_verify u on u.id=?
                 where k.id=? and k.target='esp32' and k.action='hid_click' and k.status='done'
                 and k.device_id=u.device_id and julianday(k.finished_at) between julianday(u.started)-1./86400 and julianday(u.finished)
                 and (?+0.01)>=(julianday(k.finished_at)-2440587.5)*86400
                 and ?<(julianday(u.finished)-2440587.5)*86400+1.1''',(j['verification_id'],pair['command'],a,b)).fetchone() is not None
    except (OSError,sqlite3.Error,KeyError,TypeError,ValueError):return False
def receipt(run,job,data):
    r,j=dict(run),dict(job)
    if (r['mode']=='live' and not r['prepare_only'] and j['state']=='verified' and
        all(j[k]==r[k] for k in ('device_id','job_id','version_id','platform')) and proof(j,data)):return True
    return False

def crop_duration(raw,match,seconds,ocr):
    # Read a badge whose thin white digits straddle a light/dark border.
    from PIL import ImageFilter,ImageChops
    _,x,y=match
    if abs(x-1/6)>.002 or abs(y-.226)>.016:return False
    pic=Image.open(io.BytesIO(raw)).convert('RGB');w,h=pic.size
    box=pic.crop((round(.218*w),round((y+.043)*h),round(.327*w),round((y+.071)*h)))
    a=box.resize((box.width*4,box.height*4)).getchannel('R')
    g=a.filter(ImageFilter.GaussianBlur(19))
    for cut,side in [(112,240),(120,215),(100,330)]:
        bg=ImageChops.darker(a.point(lambda v:0 if v>233 else 255),g.point(lambda v:0 if v<cut else 255))
        mask=ImageChops.lighter(bg,a.point(lambda v:0 if v>137 else 255))
        b=io.BytesIO();mask.convert('RGB').resize((side,round(side*.58))).save(b,'PNG')
        values=ocr(b.getvalue())
        if len(values)==1:
            m=re.fullmatch(r'(\d{1,2})[:：]([0-5]\d)',values[0]['text'].strip())
            if m and int(m[1])*60+int(m[2])==round(seconds):return True
    return False

def supplementary(run,data):
    """A later read-only inspection cannot replace or repair the original click receipt."""
    try:
        r=dict(run);root=Path(data)
        if (r['platform'] not in ('douyin','xhs') or r['mode']!='live' or r['prepare_only'] or r['state']!='unknown'
            or r['device_id']!=1 or not re.fullmatch('[0-9a-f]{32}',r['run_id'])):return None
        ref=root/'acceptance/F27'/('readback-'+r['run_id']+'.json')
        if not ref.is_file():return None
        meta=json.loads(ref.read_text('utf8'));rid=meta['verify']
        if meta['run']!=r['run_id'] or meta['version']!=r['version_id'] or type(rid)!=int or rid<=meta['previous']:return None
        with closing(sqlite3.connect((root/'publish_ext.db').as_uri()+'?mode=ro',uri=True,timeout=3)) as cx:
            cx.row_factory=sqlite3.Row
            j=cx.execute("""select j.*,a.executor_ref from publish_jobs j join publish_attempts a on j.job_id=a.job_id
                where j.job_id=? and j.version_id=? and j.device_id=1 and j.platform=? and j.mode='live'
                and j.state='unknown' and j.visibility='private' and j.publish_attempted=1 and j.verification_id=?""",
                (r['job_id'],r['version_id'],r['platform'],meta['previous'])).fetchone()
        if not j or j['executor_ref']!='command:'+str(meta['click']) or j['client_token']!='content-auto-'+r['run_id']:return None
        sn=json.loads(j['snapshot_json'])
        if sn.get('prepare_only') is not False or sn['platform']!=r['platform'] or r.get('author',j['author'])!=j['author']:return None
        folder=root/'u2_proofs'
        pair=json.loads((folder/('recheck-'+str(rid)+'.json')).read_text('utf8'))
        if pair['command']!=meta['click']:return None
        for field,txt in [('author',j['author']),('title',sn['title'])]:
            if not key(txt) or pair[field]!=hashlib.sha256(key(txt).encode()).hexdigest():return None
        a,b=pair['stamps']
        if not .7<=b-a<=10:return None
        with closing(sqlite3.connect((root/'app.db').as_uri()+'?mode=ro',uri=True,timeout=3)) as c:
            ok=c.execute("""select 1 from hid_u2_verify orig join hid_u2_verify ck on ck.device_id=orig.device_id
                    join commands k on k.device_id=ck.device_id
                where orig.id=? and orig.platform=? and orig.state='review' and orig.expected='private'
                  and orig.actual in ('','private') and ck.id=? and ck.device_id=1 and ck.platform=orig.platform
                  and ck.state='verified' and ck.expected='private' and ck.actual='private' and ck.digest=?
                  and coalesce(ck.draft_id,0)=0 and k.id=? and k.target='esp32' and k.action='hid_click' and k.status='done'
                  and julianday(k.finished_at) between julianday(orig.started)-1./86400 and julianday(orig.finished)
                  and julianday(ck.started) between julianday(orig.finished) and julianday(k.finished_at)+601./86400
                  and ? >= strftime('%s',ck.started)*1 and ? < strftime('%s',ck.finished)*1+1.1
                  and julianday(ck.finished)-julianday(ck.started) between 0 and 135./86400""",
                (meta['previous'],r['platform'],rid,pair['second'],meta['click'],a,b)).fetchone()
        if not ok:return None
        for name in (pair['first'],pair['second']):
            if not re.fullmatch('[0-9a-f]{64}',name):return None
            file=folder/(name+'.jpg')
            if file.resolve()!=file or hashlib.sha256(file.read_bytes()).hexdigest()!=name:return None
        return dict(verification_id=rid,previous=meta['previous'],actual='private',
                    note='私密详情已补核验 #'+str(rid)+'，原核验 #'+str(meta['previous'])+' 超时，保留原记录，禁止重发')
    except (OSError,sqlite3.Error,TypeError,ValueError,KeyError,AttributeError):return None
