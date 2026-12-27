"""Copy-first production. Fixed local state transitions; no device or external network clients."""
import os,json,hashlib,uuid,random,re,sqlite3,threading,time,collections
from pathlib import Path
from fastapi import APIRouter,HTTPException
from fastapi.responses import FileResponse
from contextlib import closing
import line_assets as b,line_maker as m,story_api as a,studio_v9 as studio,line_review as grades,line_agents as agent_rules,line_audio as audio,line_ai as ai_ledger
from story_api import fail,pack,now
import line_script26 as director, line_match27 as rank27
import line_preflight as readiness, line_senses as senses
import line_xhs27 as note27
import line_bgo30 as bgo30
router=APIRouter(prefix='/factory-v6/line')
mutex=threading.RLock()
auto_mutex=threading.RLock()
auto_threads={}
AUTO_NAMES={2:'发布平台',3:'业务板块',4:'文案生成',5:'分镜时间线',6:'素材匹配',7:'机器质量门',8:'内部渲染',9:'只读预检',10:'本机验收记录'}
AUTO_RUNNING={2:'平台已确认',3:'业务已确认',4:'文案已生成',5:'分镜已生成',6:'素材匹配中',7:'自动质检中',8:'渲染中',9:'试运行中',10:'回传确认中'}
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
    note27.assign(t,x,p,ok)
def putlayer(x,role,at,duration,width=194,side='右',volume=0,green=False,label='',start=0,size='中',audio_seconds=None,source_seconds=None,pad_mode=''):
    return dict(id=x['id'],sha=x['sha'],role=role,at=round(at,3),start=start,seconds=round(duration,3),source_seconds=round(duration if source_seconds is None else source_seconds,3),pad_mode=pad_mode,audio_seconds=round(duration if audio_seconds is None else audio_seconds,3),path=x['path'],name=x['name'],audio=x['audio'],side=side,width=width,size=size,volume=volume if x['audio'] else 0,green=green,label=label,tags=x['tags'],rights=x['rights'],labelRev=x.get('labelRev',0),scope=x.get('scope',''),kind=x.get('kind',''),checked=bool(x.get('checked') or x.get('fixed')))
AUX=['绿幕']
def candidates(c,role,action='',mood=''):
    rows=c.execute("select info from assets where role=? order by json_extract(info,'$.checked') desc,id",(role,)).fetchall()
    result=[]
    for raw, in rows:
        x=json.loads(raw)
        if not (x.get('checked') or x.get('fixed')):continue
        if x.get('quality')=='blocked' or role=='绿幕' and x.get('quality')=='review':continue
        if role=='绿幕' and x.get('scope')!=action:continue
        if role!='绿幕' and action and not (action in x['tags'] or mood in x['tags']):continue
        result.append(x)
    return result

def rotating_pick(c,options,bucket,used=(),excluded=()):
    """Persistent least-recent cursor; all choices stay inside the fixed matcher."""
    blocked=set(used)|set(excluded)
    available=[x for x in options if x['sha'] not in blocked]
    if not available:return None
    registry=b.meta(c,'f18_rotation',{})
    cursor=int(registry.get(bucket,0) or 0)
    chosen=available[cursor%len(available)]
    registry[bucket]=cursor+1
    b.setmeta(c,'f18_rotation',registry)
    return chosen


def base_options(c,t):
    typ='图片' if t['platform']=='xhs' else '视频'
    if typ=='图片':
        raw=c.execute("select info from assets where role='底图' and scope=? and kind='图片' order by id",(scope(t),)).fetchall()
    else:
        raw=c.execute("select info from assets where role='底图' and scope=? and kind in ('视频','动图','图片') order by id",(scope(t),)).fetchall()
    raw=[json.loads(v[0]) for v in raw]
    raw=[x for x in raw if Path(x['path']).is_relative_to(b.folder(t['board'],t['platform']))]
    raw=[x for x in raw if (x['kind']=='图片' or x['duration']>=t['length']+(.40 if t.get('script') else 0)) and x.get('quality')!='blocked']
    return raw

@router.get('/context')
def auto_context(platform:str,board:str=''):
    board,plat=route_input(dict(platform=platform,board=board))
    t=dict(platform=plat,board=board,length=5.5)
    with b.db() as c:
        raw=base_options(c,t)
        if not raw:fail('此路线缺少可用底图')
        cursor=b.meta(c,'f18_rotation',{}).get('base:'+scope(t),0)
        choices=[v for v in raw if not rank27.reviewed().get(v['sha'],{}).get('avoid') and v.get('quality')!='review']
        selected=(choices or raw)[int(cursor)%len(choices or raw)]
        scene=readiness.library().get(selected['sha'],{}).get('image',{}).get('matches',[])
        signal=scene[0]['label'] if len(scene)>1 and scene[0]['similarity']-scene[1]['similarity']>=.012 else '场景不确定'
        signal=''.join(note27.SCENES.get(selected['sha'],[])[1:]) or rank27.reviewed().get(selected['sha'],{}).get('description') or signal
        return dict(base_sha=selected['sha'],scene=signal,foreground='图文无音轨' if plat=='xhs' else '底图和绿幕静音，按剧情配音，只匹配一个主体音效',
                    variation=c.execute("select count(*) from tasks where json_extract(info,'$.board')=? and json_extract(info,'$.platform')=?",(board,plat)).fetchone()[0])

def suggest(c,t,base=None):
    k=m.enrich(t['copy']);t['match_notes']=[]
    excluded=set(t.get('auto',{}).get('excluded',[]))
    typ='图片' if t['platform']=='xhs' else '视频'
    raw=base_options(c,t)
    if t.get('request29'):
        raw=[x for x in raw if x['rights']=='已核对' and x.get('quality')!='review' and b.PLAT[t['platform']] in x.get('usage','')]
        if typ=='图片':
            old=line_accept27.cards()['xhs']['media_sha256']
            raw=[x for x in raw if x['sha']!=old and x['sha'] in note27.SCENES]
    if not raw:return []
    if k.get('story30'):
        raw=[v for v in raw if rank27.eligible(v,t)]
        if not raw:fail('本板块缺少已核对平台授权的底图')
    smart=bool(t.get('script') or (t['platform']=='xhs' and t.get('auto',{}).get('enabled')))
    if smart:
        t['matching']=[]
        if typ=='图片':
            with a.db() as idx:
                for z in raw:
                    profile,confirmed=studio.bound(idx,z['sha'])
                    z['_profile_ok']=bool(confirmed and '小红书' in profile.get('scope','') and note27.valid(['身高'+str(profile.get('height','')),'兴趣 '+str(profile.get('hobby',''))]))
        x=base or rank27.pick(c,t,raw,'base:'+scope(t),'底图',excluded)
    else:x=base or rotating_pick(c,raw,'base:'+scope(t),excluded=excluded)
    if x is None:return []
    if t.get('auto',{}).get('enabled'):
        t['auto']['scene_aligned']=x['sha']==t['auto'].get('context_sha')
        t['auto']['basis']=readiness.library().get(x['sha'],{}).get('image',{})
    primary(t,x)
    layers=[putlayer(x,'底图',0,t['length'],540,'中央',0)]
    t['match_notes'].append('底图原声默认静音；业务场景由固定文件夹锁定')
    if typ=='图片':
        if not t.get('layers') or not t.get('tags') or t['layers'][0]['id']!=x['id']:marks(t,x)
        return layers
    used={x['sha']};at=t['split'];dual=k.get('dialogue')=='双人补刀'
    specs=[('我',k['action'],0,t['length'],'左',t['split'])] if dual else [('',k['action'],at,t['length']-at,'中央',None)]
    if dual:specs.append(('姐妹',k['partner_action'],at,t['length']-at,'右',None))
    if t.get('script'):specs=list(director.specs(t))
    for label,emotion,start,available,side,audio_seconds in specs:
        options=[v for v in candidates(c,'绿幕',emotion,k['mood']) if (v.get('audio') or k.get('story30')) and (v.get('duration') or 0)>=.12 and bgo30.eligible(t,v)]
        if t.get('script'):options=[v for v in options if v['duration']>=available+.4 and director.foreground(v)]
        if t.get('auto',{}).get('enabled'):
            # A short keyed foreground is preferable to a mostly blank green frame.
            clean=[]
            for v in options:
                hint=readiness.library().get(v['sha'],{})
                image=hint.get('image',{}).get('matches') or [{}]
                if image[0].get('label') in ('空白画面','手机截图') or (not k.get('story30') and hint.get('sound',{}).get('music',0)>.6):continue
                if v['sha'] not in used|excluded:clean.append(v)
            options=clean if k.get('story30') else (clean or options)
        if t.get('script'):
            # Prefer a single named animal subject. Exclude interview insets and multi-subject files.
            clean=[v for v in options if v['sha'] not in used|excluded and re.search('[猫狗犬兔鼠鸭鹅猴熊鸟猪狐虎鸡]',v['name'])
                   and director.foreground(v)]
            if clean:options=clean
        if smart:reaction=rank27.pick(c,t,options,'green:'+emotion,'绿幕',used|excluded,len(layers)-1)
        else:reaction=rotating_pick(c,options,'green:'+emotion,used=used,excluded=excluded)
        if reaction:
            image=readiness.library().get(reaction['sha'],{})
            if image:
                matches=image.get('image',{}).get('matches') or [{}]
                sound=image.get('sound',{}).get('top') or [{}]
                t['match_notes'].append((label or '角色')+' · 绿幕前景候选 '+matches[0].get('label','不确定')+' · 原声候选 '+sound[0].get('label','不确定'))
            source_seconds=min(reaction.get('duration') or 0,available)
            pad_mode='freeze' if source_seconds<available-.01 else ''
            reaction=putlayer(reaction,'绿幕',start,available,310,side,100,True,label,size='中',audio_seconds=audio_seconds,source_seconds=source_seconds,pad_mode=pad_mode)
            reaction['match_reason']='固定程序按角色、四情绪和持久游标轮换；只保留该角色绿幕自带音效'
            if k.get('story30'):
                reaction.update(cast_source=k['story30']['source'],usage='抖音',proof=b.row(c,reaction['id'])['proof'])
                t['match_notes'].append(label+' · '+k['story30']['genre']+' · '+reaction['cast_source']+' · '+emotion)
            layers.append(reaction);used.add(reaction['sha'])
        if reaction:
            t['match_notes'].append((label+'／' if label else '')+'情绪「'+emotion+'」→ '+reaction['name']+'；画面到片尾'+('，不足部分冻结末帧补齐' if reaction['pad_mode'] else '')+'；分时使用绿幕原音效')
        else:
            t['match_notes'].append('未找到'+(label+'／' if label else '')+'「'+emotion+'」分类中时长合格且带音效的绿幕')
    if t.get('script'):
        for z in layers[1:]:
            z['volume']=0;z['match_reason']='按剧本出场，原声静音'
            z['width']=240 if t['script']['count']==2 else 345
        t['match_notes']=[v.replace('分时使用绿幕原音效','原声静音') for v in t['match_notes']]
        if k.get('story30') and len(layers)-1!=t['script']['count']:
            fail('缺少对应情绪、来源和时长的已授权绿幕，未使用其他角色替代')
        director.sound(c,t,layers)
        return layers
    audio.match(c,t,layers)
    for layer in layers:
        if layer.get('audio_replaced_by'):
            layer['match_reason']='按角色匹配授权短音效，原声已静音'
    for effect in t['sound_effects']:
        label=effect['label']+'／'
        t['match_notes']=[j.replace('分时使用绿幕原音效','绿幕原声已替换') if j.startswith(label) else j for j in t['match_notes']]
    return layers
def bounds(t,z,x):
    if not .1<=z['seconds']<=(16 if t.get('script') else 7) or not 0<=z['at']<=t['length']-.1 or not z['at']+z['seconds']<=t['length']+.01 or not 0<=z['start']<86400:fail('图层时间无效或超过片尾')
    source_seconds=float(z.get('source_seconds',z['seconds']))
    pad_mode=z.get('pad_mode','')
    if pad_mode not in ('','freeze') or pad_mode=='freeze' and z['role']!='绿幕':fail('补帧方式仅支持绿幕末帧冻结')
    if not 0<source_seconds<=z['seconds']+.001:fail('源素材有效时长无效')
    if x['duration'] and z['start']+source_seconds>x['duration']+.02:fail('素材区间超过原片时长，请缩短片段')
    if z['volume'] and not z['audio']:fail('未检测到音轨，请确认素材')
    audio_seconds=float(z.get('audio_seconds',z['seconds']))
    if not 0<audio_seconds<=z['seconds']+.001:fail('绿幕音效时长不能超过画面对应片段')
    if z.get('size','中') not in m.GREEN_SIZES:fail('绿幕尺寸仅支持小、中、大三档')
    if not 0<=z['volume']<=100 or z['side'] not in ('左','右','中央') or not 72<=z['width']<=540 or len(z['label'])>8 or '\n' in z['label']:fail('图层参数不合法')
    a.safe_text(z['label'],{})
def review(c,t,live=False):
    m.checkcopy(t['copy'])
    if not t.get('layers'):fail('素材不足，请在已锁定的板块目录放入底图')
    if t.get('script'):
        bgo30.guard(t)
        director.check(t)
    seen=set();dual=t['copy'].get('dialogue')=='双人补刀'
    green_layers=[z for z in t['layers'][1:] if z['role']=='绿幕']
    if t['platform']=='dy' and len(green_layers)!=(2 if dual else 1):fail('双角色稿必须分别匹配“我”和“姐妹”两条不同绿幕' if dual else '旧稿必须保留一条对应情绪绿幕')
    for i,z in enumerate(t['layers']):
        x=b.row(c,z['id'])
        if x.get('quality')=='blocked':fail('素材已列入禁用清单，请更换后再质检')
        if live and x.get('quality')=='review':fail('待复核素材仅限内部试样，请先完成质量分级')
        if x['sha']!=z['sha'] or z['path']!=x['path'] or x['role']!=z['role']:fail('素材版本已变化，需重新匹配')
        if i==0:primary(t,x)
        elif x['role']!='绿幕' or t['platform']=='xhs' or x['kind']!='视频' or (not x['audio'] and not t['copy'].get('story30')):fail('需要符合剧本声音规则的通用绿幕视频')
        if i and x['sha'] in seen:fail('同一文件不能重复叠加')
        if i and x['role']=='绿幕':
            green_index=len([p for p in t['layers'][1:i+1] if p['role']=='绿幕'])-1
            expected=t['copy']['partner_action'] if dual and green_index==1 else t['copy']['action']
            if x.get('scope')!=expected:fail('绿幕情绪分类与对应角色标签不一致，请打回素材')
            if not t.get('script') and dual and (z.get('label')!=('我' if green_index==0 else '姐妹') or z.get('side')!=('左' if green_index==0 else '右')):fail('双角色绿幕必须固定为我在左、姐妹在右')
        if not t.get('script') and i and x['role']=='绿幕' and z['volume']<=0 and not any(fx.get('label')==z.get('label') for fx in t.get('sound_effects',[])):fail('绿幕原声与已匹配的独立音效不能同时为空')
        if t['copy'].get('story30') and not rank27.eligible(x,t):fail('BGO 授权或素材质量状态已变化')
        if live and not (x['rights']=='已核对' and x.get('proof') and b.PLAT[t['platform']] in x.get('usage','')):fail('来源授权或平台用途不齐，仅限内部试样')
        if x.get('labelRev',0)!=z.get('labelRev',0):fail('标注已更新，请重新匹配并复审')
        seen.add(x['sha']);bounds(t,z,x)
    audio.validate_task(c,t,live)
    audio_segments=audio.audio_segments(t)
    if any(audio_segments[i][0]<audio_segments[i-1][1]-.02 for i in range(1,len(audio_segments))):fail('前景音效必须分时播放，不能相互叠加')
    if t['platform']=='xhs':
        labels=t.get('tags',[])
        if not note27.valid(labels):fail('请重新生成两条原生标记，身高165至175和兴趣，不加艺名或标点')
        if not note27.acceptable(t['copy']['body']) or t.get('hashtags')!=note27.TOPICS:fail('小红书正文须为50至70字，五个话题单列')
        if t.get('caption_sha') and t['caption_sha']!=x['sha']:fail('配文对应的图片已更换')
        if not t.get('example'):
            p,ok=people(x)
            if not ok or p['id']!=t['person'] or p['rev']!=t['profile_rev'] or labels!=note27.labels(p['height'],p.get('hobby')):fail('本图人物资料已变动，请重新关联')
        if live and not t.get('example') and '小红书' not in p.get('scope',''):fail('人物用途尚未核对小红书')
        if live and t.get('caption_unverified'):fail('新照片需要补充场景资料或重新按图生成')
        if live and t.get('example') and not dispatch.permitted_sample(t):fail('示例身份仅供内部预览或指定私密测试，正式交接须核对人物资料')
    if live and not director.anchor_ok(t['copy']['title']):fail('作品核验需要至少 6 个有效标题字符，且至少 4 个不同字符')
    if live and t.get('script',{}).get('uncertain'):fail('剧本互动依据不清，暂留本机')
    if live and not t.get('qc',{}).get('approved'):fail('缺少本稿质量检查结果')
def choose(c,t,arr):
    if not 1<=len(arr)<=7:fail('请选择一份底图，至多六个辅助图层')
    layers=[]
    for i,u in enumerate(arr):
        x=b.row(c,u['id'])
        if not i:
            primary(t,x)
            if not t['layers'] or t['layers'][0]['id']!=x['id']:marks(t,x)
        elif x['role'] not in AUX:fail('辅助素材分类无效')
        z=putlayer(x,x['role'],float(u['at']) if i else 0,float(u['seconds']) if i else t['length'],int(u['width']),u['side'],int(u['volume']),x['role']=='绿幕',str(u.get('label','')).strip(),float(u['start']),size=str(u.get('size','中')),audio_seconds=float(u.get('audio_seconds',u['seconds'])))
        z['labelRev']=x.get('labelRev',0)
        layers.append(z)
    t['layers']=layers
    t['sound_effects']=[]
    review(c,t)
def clear(t):
    for key in ('preflight','postproduction','auto_receipt','accept','result_error'):t.pop(key,None)
    t['sound_effects']=[]
    if t.get('result'):t.setdefault('history',[]).append(t.pop('result'))
    t['qc']={};t['reason']='';t.pop('dry',None)
def new(c,board,platform,copy,n,batch,total):
    m.checkcopy(copy)
    task=dict(id=uid(),rev=0,batch=batch,number=n,total=total,board=board,platform=platform,folder=str(b.folder(board,platform)),copy=copy,length=5.5,split=2.3,fade=True,layers=[],sound_effects=[],state='待匹配',reason='',qc={},tags=[],created=now())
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
        # 新小红书任务不携带业务选择；BGO/小红书仅是共享03目录的旧索引键。
        # 文案来自独立图文模板或用户自备内容，绝不读取抖音话术库。
        return 'BGO',plat
    if board not in ('BGO','商务KTV'):fail('抖音请先选择 BGO 或商务 KTV 业务板块')
    return board,plat

def create(c,v):
    board,plat=route_input(v);b.folder(board,plat)
    automatic=bool(v.get('auto'))
    modern=automatic and plat=='dy' and v.get('script_version','F26')=='F26'
    def choices():
        if plat=='xhs':return m.xhs_scripts()
        if not modern:return m.scripts(board,plat,wb)
        return bgo30.options(board)
    qty=int(v.get('qty',1))
    if automatic and qty!=1:fail('三选一自动链每次生成 1 条内部试样')
    if not 1<=qty<=100:fail('数量需为 1 到 100')
    batch=v['token']
    if not re.fullmatch('[a-zA-Z0-9-]{12,64}',batch):fail('请重开新任务窗口')
    old=c.execute('select id from tasks where batch=? order by rowid limit 1',(batch,)).fetchone()
    if old:return read(c,old[0])
    wb=b.meta(c,'wb')
    supplied=v.get('candidate') if automatic else None
    story_only=modern and board=='BGO'
    def local_copy(reason):
        ai=v.get('ai') or {}
        return {**v,'ai_bundle':{},'ai':dict(status='local_fallback',runs=ai.get('runs',{}),message=reason)}
    if supplied is not None:
        if modern and isinstance(supplied,dict) and not supplied.get('direction'):
            supplied=dict(supplied,direction={})
        checked=agent_rules.copy_agent(board,plat,supplied)
        lacking='' if not story_only else '；'.join(x['message'] for x in checked['issues'] if x['severity']=='block') or ('' if checked['copy'].get('story30') else '缺少类型、语气、角色来源和情绪')
        if lacking:
            supplied=None;options=choices()
            v=local_copy('模型剧本不完整，已改用本地备用稿：'+lacking[:160])
        elif not checked['approved']:fail('自动文案未通过本地契约：'+'；'.join(x['message'] for x in checked['issues'] if x['severity']=='block'))
        else:
            options=[m.enrich(checked['copy'])]
            if story_only:bgo30.seal(options[0])
        if supplied is not None and (modern or plat=='xhs') and not director.anchor_ok(options[0]['title']):
            supplied=None;options=choices()
            v={**v,'ai_bundle':{},'ai':dict(status='local_fallback',runs=(v.get('ai') or {}).get('runs',{}),message='模型标题不足以核验，已自动改用本路线备用稿并重建分镜')}
    else:
        options=choices()
    if v.get('custom'):
        options=[]
        for line in v['custom'].splitlines():
            if not line.strip():continue
            cells=line.split('|')
            if len(cells) not in (5,6):fail('双角色每行请写场景句、我台词、姐妹台词、我情绪、姐妹情绪；旧稿可另加单人兼容')
            a1,a2,a3,a4,a5=cells[:5]
            if plat=='dy' and len(cells)==5:
                options.append(dict(title=a1,parts=[a2,a3],mood=m.EMOTION_MOOD.get(a4,''),action=a4,
                                    dialogue='双人补刀',partner_action=a5,partner_mood=m.EMOTION_MOOD.get(a5,''),
                                    body='我：'+a2+'；姐妹：'+a3+'。',pace='短停再接',key=uid()))
            elif plat=='dy' and cells[5]=='单人兼容':
                options.append(dict(title=a1,parts=[a2,a3],mood=a4,action=a5,dialogue='单人兼容',
                                    body=a2+'，'+a3+'。',pace='短停再接',key=uid()))
            elif plat=='xhs' and len(cells)==5:
                options.append(dict(title=a1,parts=[a2,a3],mood=a4,action=a5,dialogue='单人兼容',
                                    body=a2+'，'+a3+'。',pace='短停再接',key=uid()))
            else:fail('抖音旧稿第六段只能写单人兼容；小红书仍使用原五段格式')
    if len(options)<qty:fail('该板块独立运行，请补足本板块文案或调小数量')
    if v.get('custom') and len({tuple(x['parts']) for x in options})!=len(options):fail('同批包含重复文案')
    unique={}
    for option in options:unique.setdefault(tuple(option['parts']),option)
    options=list(unique.values())
    if len(options)<qty:fail('该板块去重后的文案不足，请补足文案或调小数量')
    used=collections.Counter(tuple(json.loads(x[0])['copy']['parts']) for x in c.execute("select info from tasks where json_extract(info,'$.board')=? and json_extract(info,'$.platform')=?",(board,plat)))
    if automatic and supplied is not None and used[tuple(options[0]['parts'])]:
        pool=choices()
        fresh=[z for z in pool if not used[tuple(z['parts'])]]
        if fresh:
            supplied=None;options=fresh
            v={**v,'ai_bundle':{},'ai':dict(status='local_fallback',runs=(v.get('ai') or {}).get('runs',{}),message='模型返回重复台词，已换用未重复的本路线文案并重建分镜')}
    if modern:
        cursor=c.execute("select count(*) from tasks where json_extract(info,'$.script.form') is not null and json_extract(info,'$.board')=?",(board,)).fetchone()[0]
        options=options[cursor%len(options):]+options[:cursor%len(options)]
    else:random.shuffle(options)
    options.sort(key=lambda z:used[tuple(z['parts'])])
    batchrows=[]
    for i,copy in enumerate(options[:qty],1):
        if automatic and supplied is None:
            copy=dict(copy);copy['generation_mode']='local-auto-generator';copy.setdefault('source','local-auto-generator')
        t=new(c,board,plat,copy,i,batch,qty)
        if modern:
            if not copy.get('direction'):director.direct(copy)
            director.plan(t)
            if story_only:bgo30.origin(t,'人工录入' if v.get('custom') else '模型' if supplied is not None else '本地备用',(v.get('ai') or {}).get('message',''))
        t['repeated']=used[tuple(copy['parts'])]
        if automatic:
            ai=v.get('ai') if isinstance(v.get('ai'),dict) else {}
            bundle=v.get('ai_bundle') if isinstance(v.get('ai_bundle'),dict) else {}
            t['internal_only']=True
            if getattr(dispatch.local,'creating',False):t['request29']=True
            t['fade']=False
            t['auto']=dict(enabled=True,context_sha=str(v.get('base_sha',''))[:64],status='queued',step=1,phase='entered',progress=0,message='路线已选择，准备自动执行 02–10',updated=now(),attempt=1,max_attempts=4,quality={},excluded=[],
                           ai=dict(status=str(ai.get('status') or 'local_fallback')[:24],model=str(ai.get('model') or '')[:100],message=str(ai.get('message') or '')[:240],
                                   models={k:str(ai.get('models',{}).get(k,''))[:100] for k in ('copy','storyboard','quality')},
                                   degraded={k:str(ai.get('degraded',{}).get(k,''))[:240] for k in ('storyboard','quality')},
                                   runs={k:str(ai.get('runs',{}).get(k,''))[:80] for k in ('copy','storyboard','quality')},
                                   cached={k:bool(ai.get('cached',{}).get(k)) for k in ('copy','storyboard','quality')}),
                           ai_bundle={k:bundle[k] for k in ('storyboard','quality') if k in bundle})
            role_sources(t)
            if any(t['auto']['ai']['runs'].values()):ai_ledger.rebind(c,t['auto']['ai']['runs'],t['id'])
        record(c,t,'自动任务创建' if automatic else '文案生成','三选一自动内部试样，不对外发布' if automatic else '待选素材');batchrows.append(t)
    for t in batchrows:draftfile(t)
    return batchrows[0]
def finish(c,t,offline=False):
    review(c,t);seq=uid();photo=t['platform']=='xhs'
    folder=b.OUT/('内部样片' if offline else '成片')/(t['board'] if t['platform']=='dy' else '小红书')
    if not b.safe(folder):fail('输出目录异常')
    folder.mkdir(exist_ok=True,parents=True)
    dest=folder/(seq+('.jpg' if photo else '.mp4'))
    try:
        if photo:
            src,meta=m.photo(t,seq,native=not offline);os.replace(src,dest)
        else:
            src,meta=m.render(t,seq);os.replace(src,dest)
        t['result']=dict(id=seq,path=str(dest),sha=a.digest(dest),meta=meta,internal=offline)
        if t.get('copy_origin'):t['result'].update(copy_rev=t['copy_origin']['rev'],copy_fingerprint=t['copy_origin']['fingerprint'])
        dest.with_suffix('.json').write_text(json.dumps(dict(task=t['id'],script=t['copy'],shots=t['timeline'],layers=t['layers'],sound_effects=t.get('sound_effects',[]),tags=t['tags'],positions=t.get('coords',[]),result=t['result'],qc=t['qc']),ensure_ascii=False,indent=2),'utf8')
        t['state']='内部待审' if offline else '待验片'
    finally:m.tidy(seq)
def result(t):
    if not t.get('result'):fail('请先渲染')
    bound=t['result'].get('copy_fingerprint')
    if bound and bound!=t.get('copy_origin',{}).get('fingerprint'):fail('成品属于旧文案版本，请重新渲染')
    p=Path(t['result']['path'])
    if not p.is_relative_to(b.OUT) or not b.safe(p) or not p.is_file() or a.digest(p)!=t['result']['sha']:fail('成品已移动或指纹改变')
    return p
class AutoHardFault(Exception):
    def __init__(self,message,node='素材',codes=()):
        super().__init__(message)
        self.node=node;self.codes=list(codes)


def auto_begin(c,t,step):
    auto=t.get('auto',{})
    auto.update(status='running',step=step,phase='entered',progress=min(80,(step-1)*10),message='正在执行 '+AUTO_NAMES[step],updated=now(),error='')
    t['state']=AUTO_RUNNING[step]
    record(c,t,'自动进入'+AUTO_NAMES[step],auto['message']);draftfile(t)


def role_sources(t):
    """State what each role really used; one ready flag never stands for all three."""
    auto=t['auto'];ai=auto['ai'];bundle=auto.get('ai_bundle',{});ready=ai.get('status')=='ready'
    rows={}
    for key in ('copy','storyboard','quality'):
        used=ready and (key=='copy' or key in bundle)
        rows[key]=dict(used='模型' if used else '本地备用',model=(ai.get('models',{}).get(key) or ai.get('model','')) if used else '',
            run=ai.get('runs',{}).get(key,''),reason='' if used else ai.get('degraded',{}).get(key) or ai.get('message') or '未取得模型结果')
    auto['roles']=rows
    return rows


def regenerate_copy(c,t,reason='文案检查未通过'):
    """Hard copy findings rotate to another local contract-valid draft; no human edit node."""
    options=m.xhs_scripts() if t['platform']=='xhs' else m.scripts(t['board'],t['platform'],b.meta(c,'wb',{}))
    if t.get('script'):options=bgo30.options(t['board'])
    current=tuple(t['copy'].get('parts',[]))
    alternatives=[x for x in options if tuple(x.get('parts',[]))!=current]
    if not alternatives:raise AutoHardFault('没有其他合格文案可自动替换','文案',['COPY_EXHAUSTED'])
    registry=b.meta(c,'f18_copy_rotation',{});bucket=t['board']+':'+t['platform']
    cursor=int(registry.get(bucket,0) or 0);chosen=dict(alternatives[cursor%len(alternatives)])
    if t.get('script') and t['board']=='BGO':chosen['generation_mode']='local-auto-replacement'
    else:chosen['source']='local-auto-hard-fault-replacement'
    registry[bucket]=cursor+1;b.setmeta(c,'f18_copy_rotation',registry)
    t['auto']['ai_bundle']={}
    t['auto']['ai'].update(status='local_fallback',message='自动换稿后重建本地分镜及质量检查，原模型结论已失效')
    t['auto'].pop('storyboard_review',None)
    # Anything derived from the old words is no longer valid. Finished files stay in history.
    clear(t);t['layers']=[];t['tags']=[];t.pop('auto_receipt',None)
    t['auto']['quality']={};t['auto'].pop('ai_review',None)
    m.checkcopy(chosen);t['copy']=chosen
    if t.get('script') and t['board']=='BGO':bgo30.origin(t,'自动换稿',reason)
    role_sources(t)
    if t.get('script'):director.plan(t)
    else:t['timeline']=m.timeline(t)


def machine_quality(c,t):
    review(c,t)
    baseline=agent_rules.quality_agent(t)
    issues=list(baseline['issues']);ai_used=False
    auto=t.get('auto',{})
    bundle=auto.get('ai_bundle',{})
    if auto.get('ai',{}).get('status')=='ready' and isinstance(bundle.get('quality'),dict):
        reviewed=agent_rules.model_quality_agent(t,bundle['quality'])
        issues.extend(reviewed['issues']);ai_used=True
    issues=[i for i in issues if i.get('code')!='VISUAL_REVIEW_REQUIRED']
    issues.append(agent_rules.problem('VISION_SCOPE','素材','抽帧检查不能确定人物身份、肖像许可、所有水印或招牌','warning'))
    unique=[];seen=set()
    for issue in issues:
        key=(issue.get('code'),issue.get('message'),issue.get('severity'))
        if key not in seen:seen.add(key);unique.append(issue)
    hard=[x for x in unique if x.get('severity')=='block']
    flags=[x for x in unique if x.get('severity') in ('warning','manual')]
    auto['quality']=dict(schema=agent_rules.SCHEMA,version=agent_rules.VERSION,issues=unique,
                         decision='hard_fault' if hard else 'flag_and_continue' if flags else 'passed',
                         local_rules=True,ai_review=ai_used,manual_wait=False,publish_action=False)
    auto['ai_review']='completed' if ai_used else 'local_fallback'
    if hard:
        raise AutoHardFault('；'.join(x['message'] for x in hard)[:220],hard[0].get('node','素材'),[x.get('code','') for x in hard])
    t['qc']=dict(approved=True,automatic=True,reviewer='机器质量门',reason='脚本与素材规则已校验，成片另做本地视听检测',at=now(),checks=['local_rules']+(['ai_review'] if ai_used else []),
                 mobile_review_required=True,flag_count=len(flags))
    return auto['quality']


def auto_execute(c,t,step):
    auto=t['auto']
    if step==2:
        route_input({'platform':t['platform'],'board':t['board'] if t['platform']=='dy' else ''})
    elif step==3:
        expected='xhs_independent' if t['platform']=='xhs' else 'dy_business'
        if t.get('route')!=expected:fail('任务业务路由不一致，请另建任务')
    elif step==4:
        m.checkcopy(t['copy'])
        copy_check=agent_rules.copy_agent(t['board'],t['platform'],t['copy'])
        if not copy_check['approved']:raise AutoHardFault('文案契约未通过','文案',[x['code'] for x in copy_check['issues'] if x['severity']=='block'])
    elif step==5:
        # The model planned against the estimate, so validate on that; measured speech sets the real cut after.
        plan=t['copy'].get('direction') if t.get('script') else None
        length,split=(plan['seconds'],plan['split']) if plan else (t['length'],t['split'])
        if plan:director.measure(t)
        else:t['timeline']=m.timeline(t)
        bundle=auto.get('ai_bundle',{})
        if auto.get('ai',{}).get('status')=='ready' and 'storyboard' in bundle:
            checked=agent_rules.model_storyboard_agent(t['board'],t['platform'],t['copy'],bundle['storyboard'],length,split)
            auto['storyboard_review']=checked
            auto['ai'].setdefault('degraded',{})
            if not checked['approved']:
                auto['ai']['degraded']['storyboard']='模型分镜与固定时间线冲突，已按原文案重建'
                auto['ai']['degraded']['quality']='模型分镜已更换，沿用本地质检'
                auto['ai_bundle']={}
                role_sources(t)
            else:
                for shot,plan in zip(t['timeline'],checked['shots']):
                    shot['visual_need']=plan['visual_need']
                    shot['planned_mood']=plan['mood']
    elif step==6:
        clear(t);lookup(c,t)
        if not t['layers']:raise AutoHardFault(t.get('reason') or '缺少本板块底图')
        roles={x['role'] for x in t['layers']}
        if t['platform']=='dy' and '绿幕' not in roles:raise AutoHardFault('缺少「'+t['copy']['action']+'」分类的可用带音效绿幕')
        if t['platform']=='dy' and t['copy'].get('dialogue')=='双人补刀' and sum(x['role']=='绿幕' for x in t['layers'])!=2:raise AutoHardFault('双角色稿缺少对应时长或情绪的绿幕，且不能重复使用同一文件')
        t['state']='机器质检中'
    elif step==7:
        machine_quality(c,t)
    elif step==8:
        if not t.get('result'):finish(c,t,offline=True)
        result(t)
        frame_report=m.verify_render(t,Path(t['result']['path']))
        t['result']['meta']['frame_check']=frame_report
        if frame_report['hard_faults']:
            raise AutoHardFault('；'.join(frame_report['hard_faults'])[:220],'渲染',frame_report.get('codes',[]))
        tracks=audio.audio_segments(t)
        for voice in t['result']['meta'].get('voices',[]):
            tracks.append((voice['start'],voice['start']+voice['seconds'],voice['role'],'tts'))
        av=senses.inspect_result(t,result(t),sorted(tracks))
        frame_report['perception']=av
        if frame_report.get('audio_check'):frame_report['audio_check']['ai_audio_listening']=bool(av['audio'])
        if av['hard_faults']:raise AutoHardFault('、'.join(av['hard_faults']),'渲染',['AV_CHECK'])
        auto['quality']['perception']=dict(frames=len(av['vision']['frames']),segments=len(av['audio']),warnings=av['warnings'])
        if av['warnings']:auto['quality']['decision']='flag_and_continue'
        t['qc']['checks']+=['clip_frames']+(['yamnet_segments'] if av['audio'] else [])
        t['accept']='本机成品已核验，未操作手机'
        t['state']='待交接'
    elif step==9:
        result(t);review(c,t)
        t['mode']='dry';t['device']=0;t['dry']=now()
        t['preflight']=readiness.preflight(c,t,review)
    elif step==10:
        dest=result(t)
        if not t.get('preflight'):t['preflight']=readiness.preflight(c,t,review)
        check=t['preflight']
        t['auto_receipt']=dict(state='local_checked',mode='dry_run',run_at=now(),device_id=0,run_id='local-'+t['id'],
                               note='仅本机验收和设备状态读取，无手机操作，无平台回执')
        t['postproduction']=dict(owner='local',auto_publish=False,read_only=True,submitted=False)
        t['state']='内部已完成'
        auto.update(status='completed',phase='completed',progress=80,message='本机完成 · 未发布 · '+('、'.join(check['blockers'][:2]) or check['policy']))
        evidence=dest.with_suffix('.json')
        if not b.safe(evidence):fail('验收记录路径异常')
        tmp=dest.with_suffix('.'+uid()+'.tmp')
        tmp.write_text(pack(dict(task=t['id'],script=t['copy'],shots=t['timeline'],layers=t['layers'],sound_effects=t.get('sound_effects',[]),
            tags=t['tags'],positions=t.get('coords',[]),result=t['result'],qc=t['qc'],preflight=check,receipt=t['auto_receipt'])),'utf8')
        os.replace(tmp,evidence)
    if step<10:
        auto.update(phase='completed',progress=min(80,step*10),message=AUTO_NAMES[step]+'已完成，继续下一站')
    auto['updated']=now()
    record(c,t,'自动完成'+AUTO_NAMES[step],auto['message']);draftfile(t)


def auto_fail(key,step,ex):
    message=str(getattr(ex,'detail',ex))[:240]
    with mutex,b.lock,b.db() as c:
        c.execute('begin immediate');t=read(c,key);auto=t.get('auto',{})
        if t['state'] in ('已暂停','已作废','转人工'):return
        auto.update(status='failed',phase='failed',step=step,error=message,message='已达自动重试上限，进入失败队列：'+message,updated=now())
        auto['failure']=dict(step=step,node=AUTO_NAMES.get(step,str(step)),message=message,attempts=auto.get('attempt',1),at=now())
        t['reason']=message;t['state']='失败队列'
        record(c,t,'进入失败队列',message);draftfile(t)


def auto_retry_or_fail(key,step,ex):
    """Persist the retry decision before starting the next attempt."""
    message=str(getattr(ex,'detail',ex))[:240]
    with mutex,b.lock,b.db() as c:
        c.execute('begin immediate');t=read(c,key);auto=t.get('auto',{})
        if t['state'] in ('已暂停','已作废','转人工'):return None
        attempt=int(auto.get('attempt',1));maximum=int(auto.get('max_attempts',4) or 4)
        if attempt>=maximum:return True
        auto['attempt']=attempt+1;auto.setdefault('retry_history',[]).append(dict(attempt=attempt,step=step,message=message,at=now()))
        auto.update(status='retrying',phase='entered',step=1,error=message,message='第 '+str(attempt)+' 次受阻，自动执行第 '+str(attempt+1)+' 次重试',updated=now())
        if step in (6,7,8):
            excluded=set(auto.get('excluded',[]));excluded.update(x.get('sha') for x in [*t.get('layers',[]),*t.get('sound_effects',[])] if x.get('sha'));auto['excluded']=sorted(excluded)
        if (isinstance(ex,AutoHardFault) and ex.node=='文案') or step in (4,5):
            regenerate_copy(c,t,message)
        t['layers']=[];t['tags']=[];t.pop('auto_receipt',None);t['state']='自动重试中'
        record(c,t,'自动重试',auto['message']);draftfile(t)
        return False


def run_auto(key):
    step=1;failure=None
    while True:
        try:
            with b.db() as c:
                t=read(c,key);auto=t.get('auto',{})
                if t['state'] in ('已暂停','已作废','转人工'):return
                start=int(auto.get('step',1) or 1)
                if auto.get('phase')=='completed' and 2<=start<10:start+=1
                start=max(2,min(10,start))
            for step in range(start,11):
                with mutex,b.lock,b.db() as c:
                    c.execute('begin immediate');t=read(c,key)
                    if t['state'] in ('已暂停','已作废','转人工'):return
                    auto_begin(c,t,step)
                with mutex,b.lock,b.db() as c:
                    c.execute('begin immediate');t=read(c,key)
                    if t['state'] in ('已暂停','已作废','转人工'):return
                    auto_execute(c,t,step)
            return
        except Exception as ex:
            failure=ex
            try:
                decision=auto_retry_or_fail(key,step,ex)
                if decision is None:return
                if decision:break
            except Exception as retry_error:
                failure=retry_error;break
            time.sleep(.15)
    auto_fail(key,step,failure)


def ensure_auto(key):
    with auto_mutex:
        old=auto_threads.get(key)
        if old and old.is_alive():return
        worker=threading.Thread(target=run_auto,args=(key,),daemon=True,name='line-auto-'+key[:8])
        auto_threads[key]=worker;worker.start()


def resume_autos():
    """Rebuild in-memory workers from durable entered/completed checkpoints."""
    with b.db() as c:
        rows=c.execute("select id from tasks where json_extract(info,'$.auto.enabled')=1 and json_extract(info,'$.auto.status') in ('queued','running','retrying')").fetchall()
        for row, in rows:
            t=read(c,row);t['auto']['status']='queued';t['auto']['message']='服务已恢复，从持久检查点续跑';t['auto']['updated']=now();record(c,t,'断点续跑',t['auto']['message']);draftfile(t)
    for row, in rows:ensure_auto(row)
    return len(rows)


def update(c,t,v):
    op=v['op'];reason=str(v.get('reason','')).strip()[:220]
    if t.get('package'):fail('已交接的版本只读，若需修改请另建任务')
    if t['state']=='已作废':fail('作废任务仅供查阅')
    if t['state']=='已暂停' and op not in ('resume','cancel'):fail('任务已暂停')
    if t.get('auto',{}).get('status') in ('queued','running','retrying') and op not in ('pause','cancel','manual'):fail('自动链正在运行，可暂停、转人工或作废，不要并发改稿')
    if t.get('script') and op in ('copy','time','layers','match','shuffle'):
        fail('F26 剧本使用统一时间轴，修改请先另存为手工稿')
    if op=='auto_retry':
        if t.get('auto',{}).get('status') not in ('failed','blocked','awaiting_review','completed'):fail('当前自动任务不需要重试')
        clear(t);t['layers']=[];t['tags']=[];t.pop('auto_receipt',None);t['state']='待匹配'
        t['auto'].update(status='queued',step=1,phase='entered',progress=0,message='已收到重试请求，将重新核对整条内部生产链',error='',updated=now())
        t['auto']['attempt']=1;t['auto']['max_attempts']=4;t['auto']['excluded']=[];t['auto'].pop('failure',None);t['reason']=''
    elif op in ('copy','time'):
        clear(t)
        if op=='copy':
            z={k:str(v.get(k,t['copy'].get(k,''))).strip() for k in ('title','body','mood','action','pace','meme','reaction_type','dialogue','partner_action','partner_mood')}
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
            t['tags']=note27.labels(t['tags'][0][2:],hobby)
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
        if t.get('auto'):t['auto'].update(status='manual' if op=='manual' else 'blocked',message='已转人工处理' if op=='manual' else '已退回人工修改',updated=now())
    elif op=='pause':
        t['before']=t['state'];t['state']='已暂停'
        if t.get('auto'):t['auto'].update(status='paused',message='自动链已暂停',updated=now())
    elif op=='resume':
        if t['state']!='已暂停':fail('当前未暂停')
        t['state']=t.pop('before')
        if t.get('auto'):t['auto'].update(status='queued',message='已恢复，将重新校验后继续',updated=now())
    elif op=='cancel':
        if not reason:fail('请填写作废原因')
        t['state']='已作废';t['reason']=reason
        if t.get('auto'):t['auto'].update(status='cancelled',message='任务已作废',updated=now())
    elif op=='stage26':
        if t.get('request29') and not (dispatch.owner() and dispatch.active['id']==t['id']):fail('F29 交接仅由原任务执行')
        if not (t.get('internal_only') and t.get('auto',{}).get('status')=='completed' and t['state']=='内部已完成'
                and t.get('dry') and t.get('result',{}).get('internal') and t.get('qc',{}).get('automatic')
                and (t.get('script') or t['platform']=='xhs')):fail('只允许已完成的本机成品交接')
        if not v.get('confirm') or v.get('device') not in (1,2) or v.get('mode') not in ('prep','private'):fail('请选择交接方式和设备并确认')
        source=result(t)
        proof=t['result']['meta'].get('frame_check',{})
        if (proof.get('hard_faults') or not proof.get('perception') or proof['perception'].get('hard_faults') or
            t['result']['sha']!=t.get('preflight',{}).get('result_sha')):fail('缺少完整本机验收凭证，请重建任务')
        review(c,t,True)
        import factory_link,shutil
        from line_bridge import deliver
        factory_link.check_devices([v['device']])
        t.update(mode=v['mode'],device=v['device'],local_result=t['result'])
        if t['platform']=='xhs':
            finish(c,t,offline=False)
            proof=m.verify_render(t,result(t))
            if proof['hard_faults']:fail('干净底图校验失败，无法交接')
            t['result']['meta']['frame_check']=proof
        else:
            seq=uid();folder=b.OUT/'成片'/t['board']
            if not b.safe(folder):fail('交接目录异常')
            folder.mkdir(parents=True,exist_ok=True)
            dest=folder/(seq+'.mp4')
            with source.open('rb') as fi,dest.open('xb') as fo:shutil.copyfileobj(fi,fo)
            t['result']=dict(t['result'],path=str(dest),id=seq,internal=False)
            result(t)
        t['package']=deliver(t);t['state']='待确认稿'
        t['internal_only']=False
        t['auto']['message']='交接完成，尚未执行手机任务'
        reason='本机验收稿转待确认稿，原试样与凭证保留，未操作设备'
    elif op in ('dry','handoff'):
        if t['state']!='待交接':fail('请先验片')
        if op=='handoff' and t.get('internal_only'):fail('三选一自动链只生成内部试样；请另存后完成人工实看、授权与发布确认')
        result(t);review(c,t,op=='handoff')
        t['mode']=v.get('mode','dry');t['device']=int(v.get('device') or 0)
        if op=='dry':t['dry']=now();reason='本机试运行通过，未执行手机操作'
        else:
            if not t.get('dry') or not v.get('confirm'):fail('请先完成本机试运行和交接确认')
            if t['mode'] not in ('prep','private','dry'):fail('执行方式无效')
            if t['mode']!='dry' and t['device'] not in (1,2):fail('仅支持 1 或 2 号机')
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
        tasks=[dict(x) for x in c.execute("select id,batch,rev,status,json_extract(info,'$.request29') as f29,json_extract(info,'$.board') as board,json_extract(info,'$.platform') as platform,json_extract(info,'$.copy.title') as title,json_extract(info,'$.number') as n,json_extract(info,'$.total') as qty from tasks order by rowid desc")]
        for item in tasks:
            if item.pop('f29',False):
                dispatched=dispatch.status(item['id'])
                if dispatched and not dispatched.get('active') and dispatched.get('mode')=='private' and (dispatched.get('attempted') or dispatched.get('proof')):
                    from line_bridge import reconcile,receipts
                    full=read(c,item['id'])
                    try:
                        dispatched=reconcile(full,dispatched,receipts(full))
                    except (KeyError,TypeError,sqlite3.Error,OSError,ValueError):
                        dispatched=dict(dispatched,phase='stopped',proof=None,attempted=True,error='凭证不可读')
                item['status']=dispatch.display(dispatched) or item['status']
        wb=b.meta(c,'wb',{})
        devs=[];gate={'active_platform':'paused','strict_mutex':True}
        main=a.HOME/'data/app.db'
        if main.exists():
            with closing(sqlite3.connect(main.as_uri()+'?mode=ro',uri=True)) as src:
                devs=[x[0] for x in src.execute('select id from devices where enabled=1 order by id')]
                saved=src.execute("select value from settings where key='platform_gate'").fetchone()
                if saved:
                    try:gate=json.loads(saved[0])
                    except (ValueError,TypeError):gate={'active_platform':'paused','strict_mutex':True,'error':'总闸配置无法读取'}
        return dict(version='20261223-F32c',boards=b.boards(),counts=counts,tasks=tasks,wb=dict(stories=wb['stories'],reviews=wb['reviews']),scan=b.meta(c,'scan'),progress=b.state,root=str(b.ROOT),base=str(b.SOURCE),folders={k:str(v) for k,v in b.FIXED.items()},copy_dirs={k:str(v) for k,v in b.COPY.items()},green_dir=str(b.GREEN),emotion_folders={k:str(v) for k,v in b.EMOTION_DIRS.items()},out=str(b.OUT),devices=devs,platform_gate=gate,audio=audio.summary(c,compact=True),phone_preflight=readiness.device_status())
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
        if t.get('result'):
            try:result(t)
            except (HTTPException,OSError):t['result_error']='成品已移动、缺失或内容已变化，需重新生成'
        if t.get('package'):
            from line_bridge import receipts
            t['receipts']=receipts(t)
        if t.get('request29'):
            from line_bridge import reconcile
            t['dispatch29']=reconcile(t,dispatch.status(key),t.get('receipts',[]))
        return t
@router.get('/inspect-device/{key}')
def inspect_device(key:str):
    # Recalculate on request only. No task, mode, gate, phone or published record is changed.
    with b.db() as c:
        t=read(c,key)
        if not t.get('result') or t.get('package') or t.get('auto',{}).get('status') not in ('completed','awaiting_review'):fail('仅限未交接的本机成品重新预检')
        result(t)
        data=readiness.preflight(c,t,review)
        data['blockers']=list(dict.fromkeys(data['blockers']))
        return data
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
    def scan_all():
        b.scan()
        with b.db() as c:audio.scan(c)
    if not b.state['running']:threading.Thread(target=scan_all,daemon=True).start()
    return dict(ok=True)
@router.get('/audio')
def audio_desk(page:int=0,pool:str='',q:str='',sha:str=''):
    with b.db() as c:return audio.summary(c,page=page,pool=pool,q=q,sha=sha)

@router.get('/audio/play/{key}')
def audio_preview(key:str):
    if not re.fullmatch('[a-f0-9]{64}',key):fail('音效编号无效')
    with b.db() as c:
        row=c.execute('select info from audio_assets where sha=?',(key,)).fetchone()
        if not row:fail('音效不存在')
        item=json.loads(row[0])
        if not audio.intact(item):fail('音效指纹发生变化')
        return FileResponse(Path(item['path']),headers=a.HEAD)

@router.post('/audio/scan')
def audio_scan():
    try:
        with mutex,b.lock,b.db() as c:return audio.scan(c)
    except (ValueError,TypeError,OSError,sqlite3.Error) as ex:fail('音效扫描未完成：'+str(ex)[:180])
@router.post('/audio/tag')
def audio_tag(v:dict):
    try:
        with mutex,b.lock,b.db() as c:return audio.apply_ai(c,str(v.get('sha','')),v.get('report'),str(v.get('model','')))
    except (ValueError,TypeError,OSError,sqlite3.Error) as ex:fail('音效AI标签未保存：'+str(ex)[:180])
@router.post('/audio/rights')
def audio_rights(v:dict):
    try:
        with mutex,b.lock,b.db() as c:return audio.set_rights(c,str(v.get('sha','')),str(v.get('rights','')))
    except (ValueError,TypeError,OSError,sqlite3.Error) as ex:fail('音效授权未保存：'+str(ex)[:180])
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
        auto_key=None
        if v['op']=='bind':return bind_photo(v)
        with mutex,b.lock,b.db() as c:
            c.execute('begin immediate')
            op=v['op']
            if op=='create':t=create(c,v)
            elif op in ('assign','unassign','mark'):return change(c,v)
            else:
                t=read(c,v['id'])
                if dispatch.active.get('id')==t['id'] and not dispatch.owner():fail('真机任务运行中，稿件已锁定')
                if t['rev']!=v['rev']:fail('此稿已在其他页面更新，请刷新')
                if op=='clone':
                    old=t;t=new(c,t['board'],t['platform'],t['copy'],1,uid(),1)
                    if old.get('script'):t['copy']=dict(t['copy']);t['copy'].pop('direction',None)
                    t['parent']=old['id'];record(c,t,'另存改版');draftfile(t)
                else:update(c,t,v)
            if t.get('auto',{}).get('enabled') and ((op=='create' and v.get('auto') and t['auto'].get('status')=='queued') or op in ('auto_retry','resume')):auto_key=t['id']
            result_payload=dict(id=t['id'],rev=t['rev'],state=t['state'])
        if auto_key:ensure_auto(auto_key)
        return result_payload
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError):fail('请检查输入、图层、路径或重新打开任务')
    except (sqlite3.Error,OSError) as ex:fail('本机文件或数据暂不可用，请检查后重试。'+str(ex)[:160])

import line_accept27
line_accept27.attach(router)

import line_dispatch29 as dispatch
dispatch.attach(router)
