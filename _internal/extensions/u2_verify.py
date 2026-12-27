"""Local evidence classifier. It never drives a phone or calls a publishing endpoint."""
from pathlib import Path
import json,hashlib,time,sqlite3,subprocess,sys,threading,os,re,io,unicodedata
from PIL import Image
from fastapi import Request,HTTPException
from fastapi.responses import FileResponse
import ops_api

def clean(x):
    return ''.join(c for c in unicodedata.normalize('NFKC',str(x)).lower() if c.isalnum())
def recent_xhs(text,submitted=None):
    if re.match(r'^(刚刚|[1-9]分钟前)',clean(text)):return True
    # The author view may show local calendar time instead of relative minutes.
    t=re.match(r'^今天([01]?\d|2[0-3]):([0-5]\d)(?!\d)',unicodedata.normalize('NFKC',text).replace(' ',''))
    if not t or not submitted:return False
    now=time.time()
    if not 0<=now-submitted<=660:return False
    stamp=time.localtime(submitted)
    return (time.strftime('%Y%m%d',stamp)==time.strftime('%Y%m%d',time.localtime(now))
            and (int(t[1]),int(t[2]))==(stamp.tm_hour,stamp.tm_min))
def classify(rows,pixels,platform,author,anchor,submitted=None):
    name=clean(author);key=clean(anchor)
    if len(name)<2 or len(key)<6 or len(set(key))<4:return 'invalid'
    def region(a,b,l=0,r=1):
        return [z for z in rows if a<=z['y']<=b and l<=z['x']<=r]
    def words(rr):return ''.join(clean(z['text']) for z in sorted(rr,key=lambda z:(round(z['y']*90),z['x'])))
    bottom=words(region(.60,1))
    if any(k in bottom for k in ('存草稿','发笔记','发布笔记','发作品','发布失败','重新发布','重新上传','发布中','上传中','审核未通过','审核中','添加标题','保存至草稿')):return 'editor'
    if platform=='douyin':
        side=words(region(.48,.96,.79))
        if not all(z in side for z in ('评论','收藏','更多')):return 'not_detail'
        def dy_name(line):
            title=re.split(r'[（(]|[·•]\s*(?:刚刚|\d+分钟前)',line,1)[0]
            return clean(title)
        authorlines=[z for z in region(.52,.91,0,.52) if dy_name(z['text'])==name]
        if not authorlines:return 'author'
        ay=authorlines[0]['y']
        if not any(re.search(r'刚刚|(?<!\d)[1-9]分钟前',z['text']) for z in region(ay-.009,ay+.015)):return 'time'
        lines=region(ay+.012,.926,0,.77)
        if key not in words(lines):return 'content'
        public=any(clean(z['text'])=='公开' for z in region(.90,.985,.80))
        # A caption containing 私密 does not prove privacy. Require the lock outline as well.
        w,h=pixels.size
        def ink(rx1,ry1,rx2,ry2):
            return sum(min(pixels.getpixel((int(x*w/1080),int(y*h/2460))))>160 for x in range(rx1,rx2,2) for y in range(ry1,ry2,2))
        lock=(ink(956,2296,1003,2352)>90 and ink(969,2326,991,2341)<8
              and ink(970,2297,988,2309)>5 and ink(958,2322,967,2344)>8 and ink(992,2322,1002,2344)>8)
        private=lock and any(clean(z['text']).endswith('私密') for z in lines)
    elif platform=='xhs':
        if not any(clean(z['text'])==name for z in region(.03,.151,.04,.49)):return 'author'
        page=words(region(.22,.985))
        footer=words(region(.89,.984))
        own=('编辑和权限设置' in footer and all(t in footer for t in ('点赞','收藏','评论')))
        if '评论' not in page or ('赞和收藏' not in page and not own) or '浏览' not in page:return 'not_detail'
        if not any(recent_xhs(z['text'],submitted) and z['x']<.35 and abs(z['y']-v['y'])<.025 for z in rows for v in rows if v['x']>.55 and '浏览' in v['text']):return 'time'
        if key not in words(region(.2,.81)):return 'content'
        options=region(.42,.98,.04,.42)
        public=private=False
        if '仅互关好友可见' in page or '不给谁看' in page:
            # With a visibility sheet open, only the row with a red check counts.
            chosen=[]
            w,h=pixels.size
            for opt in options:
                t=clean(opt['text'])
                if t not in ('公开可见','仅自己可见','仅互关好友可见'):continue
                reds=0
                for y in range(int(h*(opt['y']-.006)),min(h,int(h*(opt['y']+.022))),2):
                    for x in range(int(w*.86),int(w*.975),2):
                        r,g,b=pixels.getpixel((x,y))
                        if r>180 and r-g>65 and r-b>35:reds+=1
                if reds>=max(6,12*(w/1080)**2):chosen.append(t)
            private=chosen==['仅自己可见'];public=chosen==['公开可见']
        elif '编辑和权限设置' in words(region(.83,1)):
            private=any(clean(z['text'])=='仅自己可见' for z in region(.86,.99,0,.3))
            public=any(clean(z['text'])=='公开可见' for z in region(.86,.99,0,.3))
    else:return 'invalid'
    return ('private' if private else 'public') if private!=public else 'visibility'

def inspect_frame(raw,job):
    if not raw or len(raw)>12*1024*1024:return 'frame'
    with Image.open(io.BytesIO(raw)) as im:
        if im.width*im.height>14000000 or im.width>=im.height:return 'frame'
        pix=im.convert('RGB')
    py=Path(sys.executable).with_name('python.exe')
    proc=subprocess.run([str(py),'-B',str(Path(__file__).with_name('u2_reader.py'))],input=raw,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:raise RuntimeError('OCR failed')
    rows=json.loads(proc.stdout)
    state=classify(rows,pix,job['platform'],job['author'],job['anchor'],job.get('submitted',job.get('start') if job.get('command') else None))
    if state=='author' and job['platform']=='xhs':
        # Re-read the profile name separately if OCR merged the avatar with the header.
        w,h=pix.size
        box=pix.crop((int(w*.218),int(h*.046),int(w*.885),int(h*.111)))
        buf=io.BytesIO();box.save(buf,'PNG')
        result=subprocess.run([str(py),'-B',str(Path(__file__).with_name('u2_reader.py'))],input=buf.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=9,creationflags=subprocess.CREATE_NO_WINDOW)
        for z in json.loads(result.stdout):
            if z['x']<.06 and clean(z['text'])==clean(job['author']):
                rows.append(dict(x=.23,y=.07,text=z['text']))
        state=classify(rows,pix,job['platform'],job['author'],job['anchor'],job.get('submitted',job.get('start') if job.get('command') else None))
    if state=='content' and job['platform']=='xhs':
        w,h=pix.size
        # Re-read only the visible title line, independent of the expected spelling.
        for z in list(rows):
            if z['x']>.12 or not .2<z['y']<.81 or not clean(z['text']).startswith(clean(job['anchor'])[:3]):continue
            y=z.get('cy',z['y'])
            for top in (y-.026,round(y,2)-.027):
                box=pix.crop((int(w*.016),int(h*top),int(w*.55),int(h*(top+.055)))).convert('L')
                box=box.resize((box.width*75//100,box.height*75//100),Image.Resampling.LANCZOS).point(lambda v:0 if v>90 else 255)
                buf=io.BytesIO();box.save(buf,'PNG')
                res=subprocess.run([str(py),'-B',str(Path(__file__).with_name('u2_reader.py'))],input=buf.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=9,creationflags=subprocess.CREATE_NO_WINDOW)
                if any(clean(t['text'])==clean(job['anchor']) for t in json.loads(res.stdout)):
                    rows.append(dict(x=z['x'],y=z['y'],text=job['anchor']))
                    break
            break
        # Re-read a high-contrast title, preserving its real position and requiring exact text.
        tile=pix.crop((0,round(.20*h),round(.94*w),round(.81*h))).getchannel('G').point(lambda v:0 if v>100 else 255)
        buf=io.BytesIO();tile.save(buf,'PNG')
        res=subprocess.run([str(py),'-B',str(Path(__file__).with_name('u2_reader.py'))],input=buf.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=9,creationflags=subprocess.CREATE_NO_WINDOW)
        for z in json.loads(res.stdout):
            if clean(z['text'])==clean(job['anchor']):
                rows.append(dict(x=z['x']*.94,y=.20+z['y']*.61,text=z['text']))
        state=classify(rows,pix,job['platform'],job['author'],job['anchor'],job.get('submitted',job.get('start') if job.get('command') else None))
    if state=='time' and job['platform']=='xhs':
        # The permission sheet dims the timestamp. Read only the row alongside the view count.
        for row in rows:
            if row['x']<.55 or '浏览' not in row['text'] or not .25<row['y']<.89:continue
            w,h=pix.size
            y0=int(h*(row['y']-.042)); y1=int(h*(row['y']+.05))
            band=pix.crop((0,y0,int(w*.65),y1)).convert('L').point(lambda t:max(0,min(255,(t-35)*2)))
            buf=io.BytesIO();band.save(buf,'PNG')
            result=subprocess.run([str(py),'-B',str(Path(__file__).with_name('u2_reader.py'))],input=buf.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=9,creationflags=subprocess.CREATE_NO_WINDOW)
            for z in json.loads(result.stdout):
                if re.match(r'^(刚刚|[1-9]分钟前)',clean(z['text'])):
                    rows.append(dict(x=z['x']*.65,y=(y0+z['y']*(y1-y0))/h,text=z['text']))
            return classify(rows,pix,job['platform'],job['author'],job['anchor'],job.get('submitted',job.get('start') if job.get('command') else None))
    return state

def fingerprint(row):
    return hashlib.sha256(json.dumps([row[k] for k in ('id','platform','target_device_id','material_id','title','body','created_at')],ensure_ascii=False).encode()).hexdigest()

def install(app,auth,db_path):
    data=db_path.parent
    proofs=data/'u2_proofs'
    guard=threading.Lock()
    jobs={}
    def db():
        cx=sqlite3.connect(db_path.as_uri()+'?mode=rw',uri=True,timeout=5)
        cx.row_factory=sqlite3.Row
        return cx
    marker_routes(app,auth,db,data)
    def active(cx,job):
        if ops_api.is_manual():return False
        dev=cx.execute("""select enabled,control_mode,account_key,strftime('%s','now')-strftime('%s',phone_last_seen) age from devices where id=?""",(job['device'],)).fetchone()
        gate=cx.execute("select json_extract(value,'$.active_platform') from settings where key='platform_gate'").fetchone()
        if not dev or not dev['enabled'] or dev['control_mode']!='manual' or dev['age'] is None or dev['age']>70 or not gate or gate[0]!=job['platform']:return False
        if job.get('binding')!=dev['account_key']:return False
        if job.get('draft'):
            row=cx.execute('select * from content_drafts where id=?',(job['draft'],)).fetchone()
            if not row or row['status']!='album_saved' or fingerprint(row)!=job['fp']:return False
        return True

    def finish(job,result,reason,raw=None,seen=''):
        with guard:
            if jobs.get(job['device']) is not job:return
            with db() as cx:
                cx.execute("BEGIN IMMEDIATE")
                if raw and (time.time()>job['end'] or not active(cx,job)):result,reason,raw='review','设备、草稿或总闸变化，需人工核对',None
                digest=''
                if raw:
                    digest=hashlib.sha256(raw).hexdigest()
                    proofs.mkdir(exist_ok=True)
                    dest=proofs/(digest+'.jpg')
                    if not dest.exists():dest.write_bytes(raw)
                    if result=='verified' and (job.get('command') or job.get('previous_click')):
                        first=job['first_frame']
                        name=hashlib.sha256(first).hexdigest()
                        fp=proofs/(name+'.jpg')
                        if not fp.exists():fp.write_bytes(first)
                        pair=dict(first=name,second=digest,stamps=job['frame_times'],command=job.get('command',job.get('previous_click')),
                                  author=hashlib.sha256(clean(job['author']).encode()).hexdigest(),
                                  title=hashlib.sha256(clean(job['anchor']).encode()).hexdigest())
                        receipt=proofs/(('recheck-' if job.get('previous_click') else 'check-')+str(job['id'])+'.json')
                        receipt.write_text(json.dumps(pair),'utf8')
                    if result=='verified' and job['draft']:
                        cx.execute("update content_drafts set status='detail_verified',updated_at=strftime('%Y-%m-%d %H:%M:%f','now') where id=? and status='album_saved'",(job['draft'],))
                cx.execute("update hid_u2_verify set state=?,reason=?,actual=?,digest=?,finished=CURRENT_TIMESTAMP where id=? and state='watching'",(result,reason,seen,digest,job['id']))
            del jobs[job['device']]
    def watch(job):
        frame=data/'live'/(str(job['device'])+'.jpg')
        last=job['start'];prev='';prev_stamp=0;prev_raw=None
        notes={'editor':'仍在编辑、上传或审核中','not_detail':'未见作品详情页','author':'未匹配作者','time':'未匹配近期发布时间','content':'文案与预期不符','visibility':'可见范围未确认，请打开权限详情','frame':'画面不可用'}
        reason='未收到新的手机画面'
        try:
            while time.time()<job['end']:
                time.sleep(1.35)
                if jobs.get(job['device']) is not job:return
                with db() as cx:
                    if not active(cx,job):return finish(job,'review','设备、总闸或草稿状态变化')
                if job.get("pending_click"):continue
                last=max(last,job["start"])
                try:
                    stamp=frame.stat().st_mtime
                    if stamp<=last or not 0<=time.time()-stamp<5:continue
                    raw=frame.read_bytes()
                    if frame.stat().st_mtime!=stamp:continue
                except OSError:continue
                last=stamp
                try:seen=inspect_frame(raw,job)
                except (OSError,ValueError):continue
                if seen in ('private','public'):
                    if seen!=job['goal']:
                        return finish(job,'mismatch','可见范围与预期不符，请立即检查作品',raw,seen)
                    if seen==prev and .7<=stamp-prev_stamp<=10:
                        job['first_frame']=prev_raw
                        job['frame_times']=[prev_stamp,stamp]
                        return finish(job,'verified','两次新画面均匹配作品详情与可见范围',raw,seen)
                    prev,prev_stamp,prev_raw=seen,stamp,raw
                    reason='已匹配一次，等待第二次新画面'
                else:
                    prev='';reason=notes.get(seen,'无法判断，请人工核对')
                with db() as cx:
                    cx.execute("update hid_u2_verify set reason=? where id=? and state='watching'",(reason,job['id']))
            finish(job,'review','超时，'+reason)
        except Exception:
            finish(job,'review','本机识别失败，请检查中文 OCR 与画面')
    @app.post('/api/admin/u2/verify')
    def start(body:dict,request:Request):
        auth(request)
        try:device=int(body.get('device') or 0);draft=int(body.get('draft') or 0)
        except (ValueError,TypeError):raise HTTPException(400,'设备或草稿编号无效')
        job=dict(device=device,draft=draft,platform=str(body.get('platform')),author=str(body.get('author') or '').strip(),anchor=str(body.get('anchor') or '').strip(),goal=str(body.get('goal')))
        key=clean(job['anchor'])
        if not (job['goal'] in ('private','public') and job['platform'] in ('xhs','douyin') and 2<=len(clean(job['author']))<=40 and 6<=len(key)<=48 and len(set(key))>=4):
            raise HTTPException(400,'请填写作者显示名、至少六个字的文案特征和预期可见范围')
        with guard,db() as cx:
            if device in jobs:raise HTTPException(409,'设备正在核验')
            if len(jobs)>=2:raise HTTPException(409,'已有两台设备在核验，请稍后再试')
            dev=cx.execute('select account_key from devices where id=?',(device,)).fetchone()
            if not dev:raise HTTPException(404,'设备不存在')
            job['binding']=dev[0]
            if draft:
                row=cx.execute('select * from content_drafts where id=?',(draft,)).fetchone()
                if not row or row['platform']!=job['platform'] or row['target_device_id']!=device or key not in clean((row['title'] or '')+(row['body'] or '')):raise HTTPException(409,'核对草稿的设备、平台和文案')
                job['fp']=fingerprint(row)
            if not active(cx,job):raise HTTPException(409,'需手动接管在线手机，开启对应平台总闸，绑定草稿需已存入相册')
            job['start']=time.time();job['end']=job['start']+110
            job['pending_click']=bool(body.get("pending_click"))
            if body.get('previous_check'):
                prior=cx.execute('''select strftime('%s',k.finished_at) from commands k join hid_u2_verify v on v.id=?
                          where v.state='review' and v.expected='private' and v.device_id=? and v.platform=?
                          and k.device_id=v.device_id and k.id=? and k.action='hid_click' and k.target='esp32' and k.status='done'
                          and julianday(k.finished_at) between julianday(v.started) and julianday(v.finished)''',
                          (body['previous_check'],device,job['platform'],body.get('previous_click'))).fetchone()
                if job['platform'] not in ('douyin','xhs') or job['goal']!='private' or job['pending_click'] or draft or not prior or not 0<=time.time()-int(prior[0])<600:raise HTTPException(409,'原始点击与回读条件不符')
                job['submitted']=int(prior[0]);job['previous_click']=int(body['previous_click'])
            job['floor']=cx.execute("select coalesce(max(id),0) from commands").fetchone()[0]
            job['id']=cx.execute("insert into hid_u2_verify(platform,device_id,draft_id,expected,state,reason) values(?,?,?,?,'watching','等待发布后的作品详情页')",(job['platform'],device,draft or None,job['goal'])).lastrowid
            cx.commit()
            jobs[device]=job
            threading.Thread(target=watch,args=(job,),daemon=True).start()
            return {'id':job['id']}
    @app.post('/api/admin/u2/verify/{jid}/arm')
    def arm(jid:int,body:dict,request:Request):
        auth(request)
        with guard,db() as cx:
            job=next((j for j in jobs.values() if j['id']==jid),None)
            if not job or not job.get("pending_click") or time.time()>job['end'] or not active(cx,job):
                raise HTTPException(409,'核验未在等待本次回执')
            cmd=cx.execute("""select 1 from commands where id=? and id>? and device_id=? and target='esp32'
               and action='hid_click' and status='done' and julianday(finished_at)>julianday('now','-1 minute')
               and json_extract(payload,'$.y') between .86 and .97 and json_extract(payload,'$.x') between .48 and .96""",
               (body.get("command"),job["floor"],job["device"])).fetchone()
            if not cmd:raise HTTPException(409,'没有本次点按成功回执')
            job['start']=time.time();job['end']=job['start']+110
            job['command']=int(body['command'])
            job['pending_click']=False
        return {'ok':True}
    @app.post('/api/admin/u2/verify/{jid}/stop')
    def stop(jid:int,request:Request):
        auth(request)
        with guard:job=next((i for i in jobs.values() if i['id']==jid),None)
        if job:finish(job,'review','已手动停止，未核验')
        return {'ok':True}
    @app.get('/api/admin/u2/verify')
    def history(request:Request):
        auth(request)
        with db() as cx:
            return {'items':[dict(r) for r in cx.execute("select id,platform,device_id,draft_id,started,finished,state,reason,expected,actual,length(digest)>0 proof from hid_u2_verify order by id desc limit 40")]}
    @app.get('/api/admin/u2/verify/{jid}/proof')
    def proof(jid:int,request:Request):
        auth(request)
        with db() as cx:row=cx.execute("select digest from hid_u2_verify where id=?",(jid,)).fetchone()
        if not row or not re.fullmatch('[0-9a-f]{64}',row[0] or ''):raise HTTPException(404,'无核验图')
        f=proofs/(row[0]+'.jpg')
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=row[0]:raise HTTPException(409,'核验图校验失败')
        return FileResponse(f,media_type='image/jpeg',headers={'Cache-Control':'no-store'})

def native_boxes(im):
    # Locate the bright pin with its translucent halo, then its adjacent dark label.
    from PIL import ImageOps
    img=ImageOps.grayscale(im.resize((1080,round(1080*im.height/im.width))))
    g=img.load();w,h=img.size
    found=[]
    for y in range(int(h*.14),int(h*.78),3):
        for x in range(30,w-30,3):
            if g[x,y]<242 or g[x+12,y]>224 or g[x-12,y]>224 or g[x,y+12]>224 or g[x,y-12]>224:continue
            if min(g[x+5,y],g[x-5,y],g[x,y+5],g[x,y-5])<234:continue
            if max(g[x+9,y+9],g[x-9,y-9],g[x+9,y-9],g[x-9,y+9])>226:continue
            if any(abs(a-x)<14 and abs(b-y)<14 for a,b,_ in found):continue
            for sign in (1,-1):
                if not 0<=x+sign*126<w:continue
                top=[g[x+sign*k,y+v] for k in (65,76,88,102,113) for v in (-31,31)]
                if max(top)>110 or max(top)-min(top)>48:continue
                center=sum(top)/len(top)
                end=124
                while end<428 and 0<x+sign*end<w-1 and all(abs(g[x+sign*end,y+v]-center)<34 for v in (-22,22)):
                    end+=2
                if end<134:continue
                a,b=sorted((x+sign*36,x+sign*(end-4)))
                field=img.crop((a,y-30,b,y+30))
                found.append((x,y,field))
                if len(found)>6:return []
                break
    return found

def verify_label(raw,label):
    import asyncio
    from u2_reader import scan,scan_editor
    text=clean(label)
    if len(text)<3:return False
    im=Image.open(io.BytesIO(raw)).convert('RGB')
    w,h=im.size
    if w>=h or w*h>14000000:return False
    async def read():
        lines=await scan_editor(raw)
        toolbar=''.join(item['text'] for item in lines if item['y']>.775)
        if len([key for key in ['滤镜','文字','贴纸','裁切','裁剪','标记','调节','调整','拼图'] if key in toolbar])<2:return False
        for _,_,field in native_boxes(im):
            for scale,threshold in ((1,0),(2,150),(3,0)):
                tile=field.resize((field.width*scale,field.height*scale))
                if threshold:tile=tile.point(lambda v:0 if v>threshold else 255)
                buf=io.BytesIO();tile.save(buf,'PNG')
                hit=await scan(buf.getvalue())
                if len(hit)==1 and clean(hit[0]['text'])==text:return True
        # Require a dot directly beside the custom label, not just text printed on the photo.
        for line in lines:
            if not .12<line['y']<.83 or not line['text'].startswith(('．','.','·','。','•','●')):continue
            if clean(line['text'])==text:return True
            y=int(line['y']*h)
            box=im.crop((0,max(0,y-int(w*.08)),w,min(h,y+int(w*.11)))).convert('L')
            band=box.resize((min(2500,w*2),int(box.height*min(2500,w*2)/w)))
            buf=io.BytesIO()
            band.save(buf,'PNG')
            rows=await scan(buf.getvalue())
            if any(clean(v['text'])==text and v['text'].startswith(('．','.','·','。','•','●')) for v in rows):return True
        return False
    return asyncio.run(read())

def marker_routes(app,auth,db,data):
    @app.post('/api/admin/u2/markcheck')
    def markcheck(body:dict,request:Request):
        auth(request)
        try:did,clip,tap=[int(body[k]) for k in ('device','clip','tap')]
        except (KeyError,ValueError,TypeError):raise HTTPException(400,'缺少本次操作的指令编号')
        label=str(body.get('label','')).strip()
        with db() as cx:
            dev=cx.execute("""select model_name from devices where id=? and enabled=1 and control_mode='manual'
             and julianday('now')-julianday(esp_last_seen)<60.0/86400 and julianday('now')-julianday(phone_last_seen)<60.0/86400""",(did,)).fetchone()
            if not dev or not cx.execute("select 1 from settings where key='platform_gate' and json_extract(value,'$.active_platform')='xhs'").fetchone():raise HTTPException(409,'需要小红书总闸、人工接管和手机板子双在线')
            receipt=cx.execute("""select max((julianday(finished_at)-2440587.5)*86400),count(*) from commands where device_id=? and status='done'
              and julianday(finished_at)>julianday('now','-5 minutes')
              and ((id=? and action='set_clipboard' and json_extract(payload,'$.text')=?) or (id=? and action='hid_click' and target='esp32'))""",(did,clip,label,tap)).fetchone()
            if receipt[1]!=2:raise HTTPException(409,'文字或点按回执尚未匹配本次操作')
        source=data/'live'/(str(did)+'.jpg')
        if not source.exists():raise HTTPException(409,'无实时画面')
        stamp=source.stat().st_mtime
        if stamp<receipt[0] or not 0<=time.time()-stamp<5:raise HTTPException(409,'等待标记完成后的新画面')
        raw=source.read_bytes()
        if stamp!=source.stat().st_mtime:raise HTTPException(409,'画面正在更新，请稍后再验')
        try:
            prior=body.get('prior') or []
            if not isinstance(prior,list) or len(prior)>1 or any(not isinstance(x,str) or not 3<=len(clean(x))<=16 for x in prior):raise ValueError()
            ok=verify_label(raw,label) and all(verify_label(raw,x) for x in prior)
            w,h=Image.open(io.BytesIO(raw)).size
        except Exception:raise HTTPException(503,'未能读取标记，请检查本机中文识别组件')
        digest=hashlib.sha256(raw).hexdigest()
        with db() as cx:
            cx.execute("""insert or ignore into hid_u2_markcheck(device_id,model,width,height,clip_id,tap_id,matched,digest)
             values(?,?,?,?,?,?,?,?)""",(did,dev[0],w,h,clip,tap,ok,digest))
        return dict(matched=ok,model=dev[0],width=w,height=h)
    @app.get('/api/admin/u2/markcheck')
    def report(request:Request):
        auth(request)
        with db() as cx:
            return {'items':[dict(x) for x in cx.execute('select device_id,model,width,height,matched,clip_id,tap_id,created from hid_u2_markcheck order by id desc limit 12')]}
