"""Copy-first production. Fixed local state transitions; no device or external network clients."""
import os,json,hashlib,uuid,random,re,sqlite3,threading,time,collections
from pathlib import Path
from fastapi import APIRouter,HTTPException
from fastapi.responses import FileResponse
from contextlib import closing
import line_assets as b,line_maker as m,story_api as a,studio_v9 as studio,line_review as grades
from story_api import fail,pack,now
router=APIRouter(prefix='/factory-v6/line')
mutex=threading.RLock()
def uid():return uuid.uuid4().hex
def asset_key(slot):return slot['id']
def read(c,k):
    r=c.execute('select info from tasks where id=?',(k,)).fetchone()
    if not r:fail('找不到任务，请刷新列表')
    return json.loads(r[0])
def record(c,t,act,note=''):
    t['rev']+=1;t['updated']=now()
    c.execute('insert or replace into tasks values(?,?,?,?,?)',(t['id'],t['batch'],t['rev'],t['state'],pack(t)))
    c.execute('insert into events values(?,?,?,?)',(t['id'],t['updated'],act,note[:280]))
def scope(t):return t['board']+'/'+b.PLAT[t['platform']]
def primary(t,x):
    expected=('视频','动图','图片') if t['platform']=='dy' else ('图片',)
    if x['scope']!=scope(t) or x['role']!='底图' or x['kind'] not in expected or not Path(x.get('ref',x['path'])).is_relative_to(b.folder(t['board'],t['platform'])):fail('底图不在已锁定的板块目录，禁止借用其他板块')
def people(x):
    with a.db() as idx:
        p,ok=studio.bound(idx,x['sha'])
        return p,ok
def marks(t,x):
    if t['platform']!='xhs':return
    p,ok=people(x)
    t['person']=(p or {}).get('id','');t['profile_rev']=(p or {}).get('rev',0)
    t['example']=not ok
    if not ok:height,alias=random.choice([('165','梓涵'),('168','雅琴'),('166','沐晴'),('163','苏然'),('170','可心')])
    else:height,alias=p['height'],p['alias']
    hobby=random.choice(['高尔夫','弹钢琴','徒步','摄影','游泳','看电影']) if not ok else ''
    t['tags']=m.labels(height,alias,hobby)
    t['coords']=[[.68,.3],[.27,.68]]
def putlayer(x,role,at,duration,width=194,side='右',volume=0,green=False,label='',start=0):
    return dict(id=x['id'],sha=x['sha'],role=role,at=round(at,3),start=start,seconds=round(duration,3),path=x['path'],name=x['name'],audio=x['audio'],side=side,width=width,volume=volume if x['audio'] else 0,green=green,label=label,tags=x['tags'],rights=x['rights'],labelRev=x.get('labelRev',0))
AUX=['宠物动态','魔改搞笑','表情','动图','贴纸','转场','音效','背景音乐','配音']
def candidates(c,role,action='',mood=''):
    rows=c.execute("select info from assets where role=? order by json_extract(info,'$.checked') desc,id",(role,)).fetchall()
    result=[]
    for raw, in rows:
        x=json.loads(raw)
        if not (x.get('checked') or x.get('fixed')):continue
        if x.get('quality')=='blocked':continue
        if action and not (action in x['tags'] or mood in x['tags']):continue
        result.append(x)
    return result

def popular_bgm(c,t):
    history=b.meta(c,'bgm_use',{})
    now_ts=time.time();cutoff=now_ts-7*86400
    recent={v['sha'] for v in history.values() if v.get('at',0)>=cutoff}
    options=[x for x in candidates(c,'背景音乐') if x['audio']]
    prior=history.get(t['id'],{})
    if prior.get('at',0)>=cutoff:
        chosen=next((x for x in options if x['sha']==prior.get('sha')),None)
        if chosen:
            t['bgm_status']='已自动配置热门BGM，7天内不重复：'+chosen['name']
            return chosen
    available=[x for x in options if x['sha'] not in recent]
    if not options:
        t['bgm_status']='热门BGM曲库为空：请将歌曲放入 04_配音/热门BGM 后重新扫描'
        return None
    if not available:
        t['bgm_status']='热门BGM在7天轮换期内已全部使用，请补充曲库或等待轮换'
        return None
    prior=history.get(t['id'],{})
    chosen=random.Random(t['id']).choice(available)
    history={k:v for k,v in history.items() if v.get('at',0)>=now_ts-30*86400}
    history[t['id']]=dict(sha=chosen['sha'],id=chosen['id'],at=now_ts,name=chosen['name'])
    b.setmeta(c,'bgm_use',history)
    t['bgm_status']='已自动配置热门BGM，7天内不重复：'+chosen['name']
    return chosen

def suggest(c,t,base=None):
    k=m.enrich(t['copy']);t['match_notes']=[];t['bgm_status']=''
    typ='图片' if t['platform']=='xhs' else '视频'
    if typ=='图片':
        raw=c.execute("select info from assets where role='底图' and scope=? and kind='图片' order by id",(scope(t),)).fetchall()
    else:
        raw=c.execute("select info from assets where role='底图' and scope=? and kind in ('视频','动图','图片') order by id",(scope(t),)).fetchall()
    raw=[json.loads(v[0]) for v in raw]
    raw=[x for x in raw if Path(x['path']).is_relative_to(b.folder(t['board'],t['platform']))]
    raw=[x for x in raw if (x['kind']=='图片' or x['duration']>=t['length']) and x.get('quality')!='blocked']
    if not raw:return []
    x=base or raw[(t['number']-1)%len(raw)];primary(t,x)
    layers=[putlayer(x,'底图',0,t['length'],540,'中央',0)]
    t['match_notes'].append('底图原声默认静音；业务场景由固定文件夹锁定')
    if typ=='图片':
        if not t.get('layers') or not t.get('tags') or t['layers'][0]['id']!=x['id']:marks(t,x)
        return layers
    used={x['sha']};at=t['split']
    visual=[]
    for role in (k['reaction_type'],'宠物动态' if k['reaction_type']=='魔改搞笑' else '魔改搞笑','表情','动图'):
        visual=candidates(c,role,k['action'],k['mood'])
        if visual:
            t['match_notes'].append('梗「'+k['meme']+'」→ '+role+' → '+k['action']+' / '+k['mood'])
            break
    reaction=None
    for v in visual:
        if v['sha'] in used:continue
        duration=min(v['duration'] or 1.6,t['length']-at,3)
        if duration<.2:continue
        reaction=putlayer(v,v['role'],at,duration,220,'右',0,('绿幕' in v.get('review','') or v['id'] in ('616c90240e29c5895f98a5e7','be919f8fc72b7ea81b36ebfb','e0de3311df8c092946ff226d','5db50399fb862025bfc9fb67')))
        reaction['match_reason']='按文案梗、动作和情绪预匹配，质检可自由更换或移除'
        layers.append(reaction);used.add(v['sha']);break
    if not reaction:t['match_notes'].append('未找到符合动作/情绪标签的反应素材，请手动选择或移除该分支')
    voice=next((v for v in candidates(c,'配音','',k['mood']) if v['audio'] and v['sha'] not in used),None)
    if voice:
        duration=min(voice['duration'] or 1.6,t['length']-at,3)
        layers.append(putlayer(voice,'配音',at,duration,194,'右',72));used.add(voice['sha'])
        t['match_notes'].append('已从04配音自动配置：'+voice['name']+'；请在质检确认其情绪是否贴合')
    elif reaction and reaction['audio']:
        reaction['volume']=22;t['match_notes'].append('无匹配独立配音，暂用反应素材音轨；底图仍静音')
    else:t['match_notes'].append('未找到匹配情绪配音，可在04配音分支手动添加')
    bgm=popular_bgm(c,t)
    if bgm:
        layers.append(putlayer(bgm,'背景音乐',0,t['length'],194,'右',16));used.add(bgm['sha'])
    t['match_notes'].append(t['bgm_status'])
    return layers
def bounds(t,z,x):
    if not .1<=z['seconds']<=7 or not 0<=z['at']<=t['length']-.1 or not z['at']+z['seconds']<=t['length']+.01 or not 0<=z['start']<86400:fail('图层时间无效或超过片尾')
    if x['duration'] and z['start']+z['seconds']>x['duration']+.02:fail('素材区间超过原片时长，请缩短片段')
    if z['volume'] and not z['audio']:fail('未检测到音轨，请确认素材')
    if not 0<=z['volume']<=100 or z['side'] not in ('左','右','中央') or not 72<=z['width']<=540 or len(z['label'])>8 or '\n' in z['label']:fail('图层参数不合法')
    a.safe_text(z['label'],{})
def review(c,t,live=False):
    m.checkcopy(t['copy'])
    if not t.get('layers'):fail('素材不足，请在已锁定的板块目录放入底图')
    seen=set()
    for i,z in enumerate(t['layers']):
        x=b.row(c,z['id'])
        if x.get('quality')=='blocked':fail('素材已列入禁用清单，请更换后再质检')
        if live and x.get('quality')=='review':fail('待复核素材仅限内部试样，请先完成质量分级')
        if x['sha']!=z['sha'] or z['path']!=x['path'] or x['role']!=z['role']:fail('素材版本已变化，需重新匹配')
        if i==0:primary(t,x)
        elif x['role'] not in AUX or t['platform']=='xhs' or (x['role'] in ('音效','背景音乐','配音') and not x['audio']) or (x['role'] not in ('音效','背景音乐','配音') and x['kind'] not in ('动图','视频','图片')):fail('图层类型不符')
        if i and x['sha'] in seen:fail('同一文件不能重复叠加')
        if i and x['role'] in ('表情','动图','宠物动态','魔改搞笑') and x['checked'] and t['copy']['action'] not in x['tags']:fail('反应动作和素材标注不一致，请打回素材')
        if live and not (x['rights']=='已核对' and x.get('proof') and b.PLAT[t['platform']] in x.get('usage','')):fail('来源授权或平台用途不齐，仅限内部试样')
        if x.get('labelRev',0)!=z.get('labelRev',0):fail('标注已更新，请重新匹配并复审')
        seen.add(x['sha']);bounds(t,z,x)
    if t['platform']=='xhs':
        labels=t.get('tags',[])
        if len(labels) not in (1,2) or not re.fullmatch(r'身高 [12]\d\d [\u3400-\u9fffA-Za-z]{1,8}',labels[0]) or len(labels)==2 and not re.fullmatch(r'(兴趣|爱好) [\u3400-\u9fffA-Za-z]{1,8}',labels[1]):fail('标记需为身高加艺名，可选第二条兴趣，均不带标点')
        if not t.get('example'):
            p,ok=people(x)
            if not ok or p['id']!=t['person'] or p['rev']!=t['profile_rev'] or labels[0]!=m.labels(p['height'],p['alias'])[0]:fail('本图人物资料已变动，请重新关联')
        if live and t.get('example'):fail('随机示例身份只允许在本机预览')
        if live and len(labels)>1:fail('当前真机仅支持一个标记，请由人工决定是否保留第一条，不能静默删减')
    if live and not t.get('qc',{}).get('approved'):fail('请先完成人工质检')
def choose(c,t,arr):
    if not 1<=len(arr)<=7:fail('请选择一份底图，至多六个辅助图层')
    layers=[]
    for i,u in enumerate(arr):
        x=b.row(c,u['id'])
        if not i:
            primary(t,x)
            if not t['layers'] or t['layers'][0]['id']!=x['id']:marks(t,x)
        elif x['role'] not in AUX:fail('辅助素材分类无效')
        z=putlayer(x,x['role'],float(u['at']) if i else 0,float(u['seconds']) if i else t['length'],int(u['width']),u['side'],int(u['volume']),bool(u.get('green')),str(u.get('label','')).strip(),float(u['start']))
        z['labelRev']=x.get('labelRev',0)
        layers.append(z)
    t['layers']=layers
    review(c,t)
def clear(t):
    if t.get('result'):t.setdefault('history',[]).append(t.pop('result'))
    t['qc']={};t['reason']='';t.pop('dry',None)
def new(c,board,platform,copy,n,batch,total):
    m.checkcopy(copy)
    task=dict(id=uid(),rev=0,batch=batch,number=n,total=total,board=board,platform=platform,folder=str(b.folder(board,platform)),copy=copy,length=5.5,split=2.3,fade=True,layers=[],state='待匹配',reason='',qc={},tags=[],created=now())
    task['route']='xhs_independent' if platform=='xhs' else 'dy_business'
    task['timeline']=m.timeline(task)
    return task
def lookup(c,t):
    t['layers']=suggest(c,t)
    t['state']='待质检' if t['layers'] else '缺底图'
    t['reason']='' if t['layers'] else '本板块没有可用的'+('图片、视频或GIF（动态底图至少 '+str(t['length'])+' 秒）' if t['platform']=='dy' else '图片')+'，禁止跨板块借用。'
def draftfile(t):
    dest=b.OUT/'草稿'/(t['id']+'.json')
    if not b.safe(dest):fail('草稿目录异常')
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_suffix('.'+uid()+'.tmp')
    tmp.write_text(json.dumps(t,ensure_ascii=False,indent=2),'utf8');os.replace(tmp,dest)
def route_input(v):
    plat=v.get('platform')
    if plat not in b.PLAT:fail('请先选择发布平台')
    board=str(v.get('board','')).strip()
    if plat=='xhs':
        if board:fail('小红书为独立图文流程，不能选择 BGO 或商务 KTV')
        if not str(v.get('custom','')).strip():fail('小红书请使用自备图文文案，不调用抖音业务话术')
        # 新小红书任务不携带业务选择；BGO/小红书仅是共享03目录的旧索引键。
        return 'BGO',plat
    if board not in ('BGO','商务KTV'):fail('抖音请先选择 BGO 或商务 KTV 业务板块')
    return board,plat

def create(c,v):
    board,plat=route_input(v);b.folder(board,plat)
    qty=int(v['qty'])
    if not 1<=qty<=100:fail('数量需为 1 到 100')
    batch=v['token']
    if not re.fullmatch('[a-zA-Z0-9-]{12,64}',batch):fail('请重开新任务窗口')
    old=c.execute('select id from tasks where batch=? order by rowid limit 1',(batch,)).fetchone()
    if old:return read(c,old[0])
    wb=b.meta(c,'wb')
    options=[] if plat=='xhs' else m.scripts(board,plat,wb)
    if v.get('custom'):
        options=[]
        for line in v['custom'].splitlines():
            if not line.strip():continue
            cells=line.split('|')
            if len(cells)!=5:fail('每行请写标题、两段文字、情绪、动作，用 | 分隔')
            a1,a2,a3,a4,a5=cells
            options.append(dict(title=a1,parts=[a2,a3],mood=a4,action=a5,body=a2+'，'+a3+'。',pace='短停再接',key=uid()))
    if len(options)<qty:fail('该板块独立运行，请补足本板块文案或调小数量')
    if len({tuple(x['parts']) for x in options})!=len(options):fail('同批包含重复文案')
    used=collections.Counter(tuple(json.loads(x[0])['copy']['parts']) for x in c.execute("select info from tasks where json_extract(info,'$.board')=? and json_extract(info,'$.platform')=?",(board,plat)))
    random.shuffle(options);options.sort(key=lambda z:used[tuple(z['parts'])])
    batchrows=[]
    for i,copy in enumerate(options[:qty],1):
        t=new(c,board,plat,copy,i,batch,qty)
        t['repeated']=used[tuple(copy['parts'])]
        record(c,t,'文案生成','待选素材');batchrows.append(t)
    for t in batchrows:draftfile(t)
    return batchrows[0]
def finish(c,t,offline=False):
    review(c,t);seq=uid();photo=t['platform']=='xhs'
    folder=b.OUT/('内部样片' if offline else '成片')/t['board']
    if not b.safe(folder):fail('输出目录异常')
    folder.mkdir(exist_ok=True,parents=True)
    dest=folder/(seq+('.jpg' if photo else '.mp4'))
    try:
        if photo:
            src,meta=m.photo(t,seq);os.replace(src,dest)
        else:
            src,meta=m.render(t,seq);os.replace(src,dest)
        t['result']=dict(id=seq,path=str(dest),sha=a.digest(dest),meta=meta,internal=offline)
        dest.with_suffix('.json').write_text(json.dumps(dict(task=t['id'],script=t['copy'],shots=t['timeline'],layers=t['layers'],tags=t['tags'],positions=t.get('coords',[]),result=t['result'],qc=t['qc']),ensure_ascii=False,indent=2),'utf8')
        t['state']='内部待审' if offline else '待验片'
    finally:m.tidy(seq)
def result(t):
    if not t.get('result'):fail('请先渲染')
    p=Path(t['result']['path'])
    if not p.is_relative_to(b.OUT) or not b.safe(p) or not p.is_file() or a.digest(p)!=t['result']['sha']:fail('成品已移动或指纹改变')
    return p
def update(c,t,v):
    op=v['op'];reason=str(v.get('reason','')).strip()[:220]
    if t.get('package'):fail('已交接的版本只读，若需修改请另建任务')
    if t['state']=='已作废':fail('作废任务仅供查阅')
    if t['state']=='已暂停' and op not in ('resume','cancel'):fail('任务已暂停')
    if op in ('copy','time'):
        clear(t)
        if op=='copy':
            z={k:str(v[k]).strip() for k in ('title','body','mood','action','pace','meme','reaction_type')}
            z['parts']=[v['p0'].strip(),v['p1'].strip()];m.checkcopy(z);t['copy'].update(z)
        else:
            t['length']=float(v['length']);t['split']=float(v['split']);t['fade']=bool(v['fade'])
        t['timeline']=m.timeline(t);t['layers']=[];t['tags']=[];t['state']='待匹配'
    elif op=='match':clear(t);lookup(c,t)
    elif op=='layers':
        clear(t);choose(c,t,v['layers']);t['state']='待质检'
    elif op=='tag':
        if t['platform']!='xhs' or not t.get('layers'):fail('先匹配单图')
        clear(t)
        x=b.row(c,t['layers'][0]['id'])
        if v.get('shuffle'):marks(t,x)
        else:
            hobby=v.get('hobby','').strip()
            if hobby and not (t.get('example') or v.get('hobby_ok')):fail('请确认兴趣已核实')
            first=t['tags'][0].split(' ')
            t['tags']=[t['tags'][0]]+m.labels(first[1],first[2],hobby)[1:]
            coords=[[float(x),float(y)] for x,y in v['coords']]
            if len(coords)!=2 or any(not .05<=v<=.95 for pair in coords for v in pair) or len(t['tags'])==2 and abs(coords[0][1]-coords[1][1])<.08:fail('位置过近或超出图片')
            t['coords']=coords
        t['state']='待质检'
    elif op=='qc':
        review(c,t)
        if set(v['checks'])!=set(range(6)) or not reason or not v['user'].strip():fail('请逐项复核并写明审片人和意见')
        clear(t)
        t['qc']=dict(approved=True,reviewer=v['user'].strip()[:32],reason=reason,at=now(),checks=v['checks'])
        t['state']='待渲染'
    elif op=='render':
        if not t.get('qc',{}).get('approved') or t['state'] not in ('待渲染','渲染异常'):fail('请先完成逐项质检')
        try:finish(c,t)
        except Exception as ex:
            t['state']='渲染异常';t['reason']=str(getattr(ex,'detail',ex))[:240];reason=t['reason']
    elif op=='accept':
        if t['state']!='待验片' or not reason:fail('请先渲染并填写成片意见')
        result(t);review(c,t);t['state']='待交接';t['accept']=reason
    elif op in ['reject','manual']:
        if not reason:fail('请注明具体问题')
        node=v.get('node','素材')
        if node not in ('文案','素材','渲染'):fail('退回环节无效')
        clear(t);t['state']='转人工' if op=='manual' else '退回'+node;t['reason']=reason
    elif op=='pause':t['before']=t['state'];t['state']='已暂停'
    elif op=='resume':
        if t['state']!='已暂停':fail('当前未暂停')
        t['state']=t.pop('before')
    elif op=='cancel':
        if not reason:fail('请填写作废原因')
        t['state']='已作废';t['reason']=reason
    elif op in ('dry','handoff'):
        if t['state']!='待交接':fail('请先验片')
        result(t);review(c,t,op=='handoff')
        t['mode']=v.get('mode','dry');t['device']=int(v.get('device') or 0)
        if op=='dry':t['dry']=now();reason='本机试运行通过，未执行手机操作'
        else:
            if not t.get('dry') or not v.get('confirm'):fail('请先完成本机试运行和交接确认')
            if t['mode'] not in ('prep','private','dry'):fail('执行方式无效')
            if t['mode']!='dry' and (t['platform']!='xhs' or t['device'] not in (1,2)):fail('真机仅支持选择设备后单图验收')
            if t['device']:
                import factory_link
                factory_link.check_devices([t['device']])
            from line_bridge import deliver
            t['package']=deliver(t);t['state']='待确认稿'
    else:fail('操作无效')
    record(c,t,op,reason);draftfile(t)

@router.get('/desk')
def desk():
    with b.db() as c:
        counts=[dict(x) for x in c.execute('select role,scope,count(*) as n from assets group by role,scope order by n desc')]
        tasks=[dict(x) for x in c.execute("select id,batch,rev,status,json_extract(info,'$.board') as board,json_extract(info,'$.platform') as platform,json_extract(info,'$.copy.title') as title,json_extract(info,'$.number') as n,json_extract(info,'$.total') as qty from tasks order by rowid desc")]
        wb=b.meta(c,'wb',{})
        devs=[]
        main=a.HOME/'data/app.db'
        if main.exists():
            with closing(sqlite3.connect(main.as_uri()+'?mode=ro',uri=True)) as src:devs=[x[0] for x in src.execute('select id from devices where enabled=1 order by id')]
        return dict(version='20261217-U3.2-F12',boards=b.boards(),counts=counts,tasks=tasks,wb=dict(stories=wb['stories'],reviews=wb['reviews']),scan=b.meta(c,'scan'),progress=b.state,root=str(b.ROOT),base=str(b.DESK),folders={k:str(v) for k,v in b.FIXED.items()},copy_dir=str(b.COPY),voice_dir=str(b.VOICE),bgm_history=b.meta(c,'bgm_use',{}),out=str(b.OUT),devices=devs)
@router.get('/list')
def search(role:str='',scope:str='',q:str='',page:int=0):
    sql='select info from assets where 1=1';args=[]
    for col,val in [('role',role),('scope',scope)]:
        if val:sql+=' and '+col+'=?';args.append(val)
    if scope in b.FIXED:
        sql+=' and instr(path,?)>0';args.append(str(b.FIXED[scope]))
    if q:
        sql+=" and instr(lower(path||id||sha||json_extract(info,'$.tags')),lower(?))>0";args.append(q[:96])
    with b.db() as c:
        n=c.execute('select count(*) from ('+sql+')',args).fetchone()[0]
        items=[grades.enrich(json.loads(z[0])) for z in c.execute(sql+" order by json_extract(info,'$.checked') desc,path limit 25 offset ?",[*args,max(page,0)*25])]
        return dict(total=n,items=items)
@router.get('/task/{key}')
def detail(key:str):
    with b.db() as c:
        t=read(c,key)
        t['log']=[dict(x) for x in c.execute('select ts,action,info from events where id=? order by rowid desc limit 30',(key,))]
        if t.get('package'):
            from line_bridge import receipts
            t['receipts']=receipts(t)
        return t
@router.get('/preview/{key}')
def preview(key:str,final:bool=False):
    with b.db() as c:
        if final:p=result(read(c,key))
        else:
            x=b.row(c,key,False)
            if x['kind'] not in ('音频','图片','动图','视频'):fail('此类型不提供直接预览')
            p=Path(x['path'])
    return FileResponse(p,headers=a.HEAD)
@router.post('/scan')
def rescan():
    if not b.state['running']:threading.Thread(target=b.scan,daemon=True).start()
    return dict(ok=True)
def bind_photo(v):
    with b.db() as c:x=b.row(c,v['id'])
    if not (x['kind']=='图片' and x['role']=='底图' and x['scope'].endswith('/小红书') and x['sha']==v['sha'] and v.get('confirm')):fail('请选择本板块单图并确认本人和本图匹配')
    with a.exclusive(),a.db() as idx:
        current=studio.get(idx,'image').get(x['sha'],{})
        if current.get('person','')!=v['previous']:fail('人物关联已变化，请重开资料核对')
        pid=v['person'];p=studio.get(idx,'person').get(pid)
        if pid and (not p or p['state']!='已核实' or not p['proof'] or '小红书' not in p['scope']):fail('请先在故事工坊核实人物、依据和小红书用途')
        studio.put(idx,'image',x['sha'],dict(person=pid,verified=bool(pid),revision=p['rev'] if pid else 0,updated=now()))
    return dict(ok=True)
@router.get('/profiles/{key}')
def profiles(key:str):
    with b.db() as c:x=b.row(c,key)
    with a.db() as idx:
        return dict(current=studio.get(idx,'image').get(x['sha'],{}).get('person',''),options=[[p['id'],p['name']+' / '+p['alias']+' '+p['height']+' '+p['city']] for p in studio.get(idx,'person').values() if p['state']=='已核实' and '小红书' in p['scope']])
def change(c,v):
    x=b.row(c,v['id'])
    if x['sha']!=v['sha'] or x.get('labelRev',0)!=v.get('labelRev',0):fail('文件或标注已变化，请重载')
    if v['op']=='assign':
        board,plat=v['board'],v['platform'];scope=board+'/'+b.PLAT[plat]
        if x['role']!='待分配' or x['kind']!=('视频' if plat=='dy' else '图片'):fail('请从待分配区选对应平台视频或图片')
        if c.execute("select 1 from assets where role='底图' and sha=? and scope<>?",(x['sha'],scope)).fetchone():fail('同源素材已归到其他板块')
        path=b.folder(board,plat)/(x['id']+'.ref.json')
        if not b.safe(path) or path.exists() or not v.get('confirm'):fail('需先人工核实归属，请检查底图目录')
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('x',encoding='utf8') as f:f.write(pack({'id':x['id'],'sha':x['sha']}))
        x.update(role='底图',scope=scope,ref=str(path))
    elif v['op']=='unassign':
        if not x.get('ref') or not v.get('confirm'):fail('仅可撤回已核实的引用')
        p=Path(x.pop('ref'))
        if not p.is_relative_to(b.BASE) or p.name!=x['id']+'.ref.json':fail('引用异常')
        os.rename(p,p.with_name(p.name+'.撤回'+uid()))
        x.update(role='待分配',scope='')
    else:
        if v['rights'] not in ('待核对','仅内部','已核对'):fail('请选择授权状态')
        if v['rights']=='已核对' and not(v['proof'].strip() and v['usage'].strip() and v.get('confirm')):fail('缺少依据、允许平台或人工确认')
        quality=v.get('quality',x.get('quality',''))
        if quality not in grades.VALID:fail('质量分级无效')
        review_note=v.get('review',x.get('review','')).strip()[:200]
        if quality and not v.get('confirm'):fail('质量分级需要人工确认')
        if quality in ('review','blocked') and not review_note:fail('待复核或禁用素材必须填写具体原因')
        mark=dict(tags=v['tags'].strip()[:150],rights=v['rights'],proof=v['proof'].strip()[:200],usage=v['usage'].strip()[:120],sha=x['sha'],checked=bool(v.get('confirm')),labelRev=x.get('labelRev',0)+1,quality=quality,review=review_note)
        if mark['rights']=='已核对' and (not mark['proof'] or not mark['usage']):fail('依据不可为空')
        x.update(mark);c.execute('insert or replace into marks values(?,?)',(x['id'],pack(mark)))
    c.execute('update assets set role=?,scope=?,info=? where id=?',(x['role'],x['scope'],pack(x),x['id']))
    return x
@router.post('/apply')
def apply(v:dict):
    if b.state['running']:fail('正在刷新索引，请稍后再操作')
    try:
        if v['op']=='bind':return bind_photo(v)
        with mutex,b.lock,b.db() as c:
            c.execute('begin immediate')
            op=v['op']
            if op=='create':t=create(c,v)
            elif op in ('assign','unassign','mark'):return change(c,v)
            else:
                t=read(c,v['id'])
                if t['rev']!=v['rev']:fail('此稿已在其他页面更新，请刷新')
                if op=='clone':
                    old=t;t=new(c,t['board'],t['platform'],t['copy'],1,uid(),1)
                    t['parent']=old['id'];record(c,t,'另存改版');draftfile(t)
                else:update(c,t,v)
            return dict(id=t['id'],rev=t['rev'],state=t['state'])
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError):fail('请检查输入、图层、路径或重新打开任务')
    except (sqlite3.Error,OSError) as ex:fail('本机文件或数据暂不可用，请检查后重试。'+str(ex)[:160])
