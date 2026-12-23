"""F7.2/F8/F9. Studio-only metadata. No device dispatch or external clients."""
from pathlib import Path
from typing import Literal
from contextlib import closing
import sqlite3, json, hashlib, re, uuid, difflib, datetime
from fastapi import APIRouter
from pydantic import Field
import story_api as a
from story_api import Model,fail,pack,now
from story_content_rules import STORIES, BUSINESS, ACTIONS
router=APIRouter(prefix='/factory-v6/studio')
CONFIG=json.loads(Path(__file__).with_name('studio_defaults.json').read_text('utf-8'))
TEST=CONFIG['test']
def get(c,kind):
    records={}
    if kind in ('review','clip'):
        import line_assets as b
        if (b.STORE/'desk.db').is_file():
            with b.db() as ext:wb=b.meta(ext,'wb',{})
            if kind=='review':
                records={key:dict(status='重做',reason=(x['verdict']+'。'+x['reason'])[:178],score=x['score'],reviewer='WorkBuddy 离线复核') for key,x in wb.get('reviews',{}).items()}
            else:
                records={x['sha']:dict(actor=x['tags'].split()[0],action='跳舞',usage='辅助',start=0,end=0) for x in wb.get('files',{}).values() if ' 跳舞 ' in x.get('tags','')}
    if c.execute("select 1 from sqlite_master where name='studio_data'").fetchone():records.update({k:json.loads(s) for k,s in c.execute('select name,info from studio_data where kind=?',(kind,))})
    return records
def put(c,kind,key,v):
    c.execute("""create table if not exists studio_data(kind text,name text,info text not null,primary key(kind,name))""")
    c.execute("insert or replace into studio_data values(?,?,?)",(kind,key,pack(v)))
    return v
def templates(c):
    return {**{t['id']:dict(**t,enabled=True,rev=0) for t in CONFIG['templates']},**get(c,'template')}
def stories(c):
    return {**{t['story_id']:dict({k:sorted(v) if isinstance(v,set) else v for k,v in t.items()},line=line,enabled=True,rev=0) for line,items in STORIES.items() for t in items},**get(c,'story')}
def available(c):
    ts={t['name']:t for t in templates(c).values() if t['enabled']}
    return [dict(t,structure=ts[t['recipe']]['structure'],best_scenes=ts[t['recipe']]['best_scenes']) for t in stories(c).values() if t['enabled'] and t['recipe'] in ts]
def summary(c,samples):
    for z in samples:
        z['test']=z['id']==TEST['sample']
        z['legacy']=not z['still'] and not z['plan'].get('reaction')
    return dict(templates=list(templates(c).values()),stories=list(stories(c).values()),
        decisions=get(c,'selection'),reviews=get(c,'review'),people=get(c,'person'),bindings=get(c,'image'),
        clips=get(c,'clip'),test=TEST,policy=get(c,'policy').get('current',{'days':7,'limit':10}),revision='F9 / W2')
def checkrev(previous,v):
    if (previous or {}).get('rev',0)!=v.rev:fail('其他页面已修改这条记录，请重新打开后再试')
    return dict(**v.model_dump(exclude={'rev'}),updated=now(),rev=v.rev+1)
class Revision(Model):
    rev:int=Field(0,ge=0)
class Template(Revision):
    id:str=Field('',max_length=40)
    name:str=Field(min_length=1,max_length=20)
    structure:str=Field(min_length=2,max_length=160)
    best_scenes:list[str]=Field(default_factory=list,max_length=8)
    required_difference:str=Field('',max_length=110)
    avoid:str=Field('',max_length=110)
    enabled:bool=True
@router.post('/template')
def template(v:Template):
    with a.exclusive(),a.db() as c:
        rows=templates(c);old=rows.get(v.id)
        if v.id and not old:fail('模板不存在')
        if old and v.name!=old['name']:fail('模板名称用于绑定故事，换名请另存')
        if not old and v.name in {t['name'] for t in rows.values()}:fail('模板名已存在')
        if set(v.best_scenes)-set(a.SCENES):fail('场景无效')
        a.safe_text(v.name+v.structure,{})
        x=checkrev(old,v);x['id']=v.id or uuid.uuid4().hex
        return put(c,'template',x['id'],x)
class Script(Revision):
    story_id:str=Field('',max_length=40)
    line:Literal['BGO','商K']
    recipe:str=Field(min_length=1,max_length=20)
    topic:str=Field(min_length=1,max_length=30)
    title:str=Field(min_length=2,max_length=56)
    setup:str=Field(min_length=2,max_length=16)
    turn:str=Field(min_length=1,max_length=30)
    roles:list[str]=Field(min_length=1,max_length=5)
    actions:list[str]=Field(min_length=1,max_length=15)
    partners:list[str]=Field(default_factory=list,max_length=5)
    partner_actions:list[str]=Field(default_factory=list,max_length=15)
    mood:str=Field('',max_length=20)
    rhythm:str=Field('',max_length=40)
    enabled:bool=True
@router.post('/story')
def save_story(v:Script):
    with a.exclusive(),a.db() as c:
        rows=stories(c);old=rows.get(v.story_id)
        if v.story_id and (not old or old['line']!=v.line):fail('请选择正确的业务线')
        if v.recipe not in [t['name'] for t in templates(c).values()]:fail('请选择模板')
        if set(v.roles+v.partners)-BUSINESS[v.line]['roles'] or set(v.actions+v.partner_actions)-set(ACTIONS) or bool(v.partners)!=bool(v.partner_actions):fail('角色和动作须成对，且与当前身份匹配')
        turn=v.turn.replace('{actor}','同事')
        if re.search(r'[{}]|\r|\n',turn+v.setup) or len(turn)>16:fail('仅允许 {actor} 角色占位符，每行至多16字')
        a.safe_text(v.setup+turn+v.title+v.topic,{})
        try:a.validate_edit(v.line,v.title,'',v.setup+turn)
        except ValueError as er:fail(str(er))
        if any(r['story_id']!=v.story_id and norm(r['setup'])==norm(v.setup) for r in rows.values()):fail('已有相同事件，请修改情景')
        x=checkrev(old,v);x['story_id']=v.story_id or 'S'+uuid.uuid4().hex
        return put(c,'story',x['story_id'],x)
class Policy(Model):
    days:int=Field(ge=0,le=90)
    limit:int=Field(ge=1,le=100)
@router.post('/policy')
def policy(v:Policy):
    with a.exclusive(),a.db() as c:return put(c,'policy','current',v.model_dump())
class Decision(Model):
    status:Literal['待审','保留','淘汰','重做','通过']
    reason:str=Field('',max_length=180)
    score:int=Field(0,ge=0,le=5)
    reviewer:str=Field('',max_length=32)
@router.post('/judge/{kind}/{key}')
def judge(kind:Literal['review','selection'],key:str,v:Decision):
    if v.status in ('淘汰','重做') and not v.reason:fail('请记录退回或淘汰原因')
    if v.status=='通过' and (not v.reason or not v.reviewer or not v.score):fail('请登记审片人、评分和意见')
    with a.exclusive(),a.db() as c:
        if kind=='review':
            a.one(c,'select info from samples where id=?',key)
            if v.status=='保留':fail('样品请按审片结果登记')
        elif key not in stories(c) or v.status not in ('保留','淘汰','待审'):fail('请选择可用故事')
        return put(c,kind,key,dict(**v.model_dump(),updated=now()))
class Clip(Model):
    mood:str=Field('',max_length=20)
    action:str=Field('',max_length=20)
    actor:str=Field('',max_length=28)
    usage:Literal['不限','BGO','商K','辅助','停用']='不限'
    start:float=Field(0,ge=0,le=86400)
    end:float=Field(0,ge=0,le=86400)
    note:str=Field('',max_length=170)
    scene:str=Field('',max_length=24)
    rights:Literal['待核对','仅内部','已核对']='待核对'
    proof:str=Field('',max_length=200)
    scope:str=Field('',max_length=100)
@router.post('/clip/{key}')
def clip(key:str,v:Clip):
    if v.action and v.action not in ACTIONS or v.scene and v.scene not in a.SCENES:fail('请核对场景和动作')
    if v.rights=='已核对' and not(v.proof and v.scope):fail('核对授权需要依据和用途')
    with a.exclusive(),a.db() as c:
        x=a.asset(c,key);duration=x.get('duration') or 0
        if v.start or v.end:
            if not duration or v.start>=duration or (v.end and not v.start<v.end<=duration+.01):fail('请核对可用片段时间')
        t=v.model_dump();meta={k:t.pop(k) for k in ('action','actor','usage','start','end')}
        c.execute('insert or replace into tags values(?,?)',(x['sha'],pack(dict(**t,updated=now()))))
        return put(c,'clip',x['sha'],meta)
class Person(Revision):
    id:str=Field('',max_length=40)
    name:str=Field(min_length=1,max_length=30)
    alias:str=Field('',max_length=8)
    height:str=Field('',max_length=3)
    hobby:str=Field('',max_length=8)
    city:Literal['','深圳','广州']=''
    state:Literal['示例','待核对','已核实','停用']='待核对'
    proof:str=Field('',max_length=160)
    scope:str=Field('',max_length=90)
@router.post('/person')
def person(v:Person):
    if v.height and not re.fullmatch(r'[12]\d{2}',v.height):fail('请填写三位身高厘米数')
    if v.state=='已核实' and not(v.proof and v.scope and v.alias and v.city and v.height):fail('核实后请完整登记艺名、身高、城市、依据和用途')
    if v.hobby and not re.fullmatch(r'[\u3400-\u9fffA-Za-z]{1,8}',v.hobby):fail('兴趣不带数字或标点')
    a.safe_text(v.alias,{})
    with a.exclusive(),a.db() as c:
        rows=get(c,'person')
        if v.id and v.id not in rows:fail('资料不存在')
        if any(x['name']==v.name and v.id!=x['id'] for x in rows.values()):fail('资料代号已使用')
        x=checkrev(rows.get(v.id),v);x['id']=v.id or uuid.uuid4().hex
        return put(c,'person',x['id'],x)
class Binding(Model):
    person:str=Field('',max_length=40)
    verified:bool=False
    previous:str=Field('',max_length=40)
@router.post('/bind/{key}')
def bind(key:str,v:Binding):
    with a.exclusive(),a.db() as c:
        x=a.asset(c,key)
        if x['kind']!='image' or x['group'] not in (2,4):fail('请先选择一张原图')
        p=get(c,'person').get(v.person)
        if v.person and (not p or p['state']=='停用'):fail('请选择可用资料')
        if v.verified and (not p or p['state']!='已核实'):fail('先核实该人物资料')
        if v.previous!=get(c,'image').get(x['sha'],{}).get('person',''):fail('绑定已变化，请刷新')
        return put(c,'image',x['sha'],dict(person=v.person,verified=v.verified,revision=p['rev'] if p else 0,updated=now()))
def bound(c,sha):
    b=get(c,'image').get(sha,{})
    p=get(c,'person').get(b.get('person',''))
    return p,bool(p and p['state']=='已核实' and b.get('verified') and p['rev']==b.get('revision'))
def profile(c,sha,plan,live=False):
    if not plan.get('person') and re.search('艺名|身高',plan.get('label','')):fail('请关联人物资料后添加资料标记')
    if not plan.get('person') and not(plan.get('alias') or plan.get('height') or plan.get('city')):return
    p,ok=bound(c,sha)
    if not p or p['id']!=plan.get('person') or p['rev']!=plan.get('person_revision') or p['state']=='停用':fail('图片关联或人物资料已变动，请返回选图重新核对')
    if any(p[k]!=plan.get(k,'') for k in ('alias','height','city')):fail('艺名、身高或城市与当前图片资料不符')
    if live and not ok:fail('人物与本图尚未核对，示例和待核对资料只能内部预览')
def live_profile(c,sha,snap):
    if snap.get('platform')!='xhs':return
    tags=snap.get('image_tags',[])
    text=' '.join(str(t.get('text','')) for t in tags)
    p,ok=bound(c,sha)
    with closing(sqlite3.connect((a.HOME/'data/content_pack_ext.db').as_uri()+'?mode=ro',uri=True)) as pc:
        row=pc.execute('select client_token from publish_packages where package_id=?',(snap.get('package_id'),)).fetchone()
    key=row[0][10:] if row and row[0].startswith('f7-sample-') else ''
    if key:
        z=a.one(c,'select info from samples where id=?',key)
        if z['sha']!=sha:fail('样品图片已更换，请另建新稿')
        profile(c,sha,z['plan'],True)
        if get(c,'review').get(key,{}).get('status') in ('淘汰','重做'):fail('样品待重做或已淘汰')
        if z['plan'].get('person') and (text!=z['tag'] or z['plan']['city'] not in snap.get('hashtags',[])):fail('资料标记或城市已变化，请用已核实的样品重新备稿')
    if ok and any(t in ('深圳','广州') and t!=p['city'] for t in snap.get('hashtags',[])):fail('城市话题与所选资料不符')
    if p and not ok:fail('请先核对本图的人物授权与资料')
    import line_xhs27 as note
    labels=[t.get('text','') for t in tags]
    if note.valid(labels):
        if ok:
            if labels!=note.labels(p['height'],p.get('hobby')) or '小红书' not in p.get('scope',''):fail('请核对本人身高、兴趣和小红书用途')
            return
        # A sample may use generated example attributes only within the active, version-locked private run.
        import line_accept27
        if not key and line_accept27.private_sample(snap):return
        fail('未核实的人物标记仅用于已绑定的私密测试')
    if re.search('艺名|身高',text) and (not ok or text!='身高 '+p['height']+' '+p['alias']):fail('资料标记不符或待核对')

def norm(text):
    return ''.join(k for k in re.sub('bgo|商k|商务ktv|领队|队长','',text.lower()) if k.isalnum())
def audio(z):
    e=z['edit'];out=[]
    for k,v in z['sources'].items():
        vol={'主体':e.get('original'),'反应':e.get('react_level',e.get('sound_level')),'反应2':e.get('react2_level',e.get('sound_level')),'音乐':e.get('music_level'),'音效':e.get('sound_level')}.get(k)
        if v.get('audio') and vol:
            at=e.get('start',0) if k=='主体' else 0 if k=='音乐' else e.get('at2',e.get('reaction_at',0)) if k=='反应2' else e.get('reaction_at',0)
            out.append([v['sha'],vol,at,k]+([v['window']] if v.get('window') else []))
    return out
def compare(z,b,days):
    notes={k:[] for k in ('文案','画面','音频','历史')}
    u=z['edit'];w=b['edit']
    left,right=norm(u['body']),norm(w['body'])
    ratio=difflib.SequenceMatcher(None,left,right,autojunk=False).ratio()
    if left and (ratio>=.76 or min(len(left),len(right))>=16 and left[:8]==right[:8] and left[-8:]==right[-8:]):notes['文案'].append('正文相似 %d%%'%round(100*ratio))
    same=z['sources']['主体']['sha']==b['sources']['主体']['sha']
    if same:
        overlap=min(w['start']+w['length'],u['start']+u['length'])-max(w['start'],u['start'])
        notes['画面'].append('同图指纹' if z['still'] else '同源重合 %.1f 秒'%overlap if overlap>0 else '同源不同区间')
    for role in ('反应','反应2'):
        if role in z['sources'] and any(z['sources'][role]['sha']==b['sources'].get(r,{}).get('sha') for r in ('反应','反应2')) and u['transition']==w['transition']:notes['画面'].append(role+'与转场相同')
    other=audio(b)
    for track in audio(z):
        if track in other:notes['音频'].append(track[3]+'音轨、入点与音量相同')
        elif any(t[0]==track[0] for t in other):notes['音频'].append(track[3]+'音轨复用，入点、音量或片段不同')
    if same and z['plan']['scene']==b['plan']['scene'] and z['idea']['variables'].get('配方')==b['idea']['variables'].get('配方'):
        age=(datetime.datetime.fromisoformat(now())-datetime.datetime.fromisoformat(b['created'])).total_seconds()
        if 0<=age<days*86400:notes['历史'].append('冷却期内重复使用底图、场景和配方')
    if z['idea']['key']==b['idea']['key']:notes['历史'].append('同一故事')
    return notes
def report(c,z):
    days=get(c,'policy').get('current',{}).get('days',7)
    hits={k:[] for k in ('文案','画面','音频','历史')}
    for row in c.execute('select info from samples where id<>? order by rowid desc limit 100',(z['id'],)):
        b=json.loads(row[0])
        if b['id']==TEST['sample']:continue
        for k,v in compare(z,b,days).items():
            for reason in v:
                if len(hits[k])<5:hits[k].append(reason+' · '+b['id'][:7])
    return hits

def pool(c,p):
    decisions=get(c,'selection')
    rows=[x for x in available(c) if x['line']==p.line and decisions.get(x['story_id'],{}).get('status')!='淘汰' and (not p.story_id or x['story_id']==p.story_id)]
    return rows
def validate_sources(c,p,subject):
    tags=get(c,'clip')
    for role in ['asset','reaction','reaction2']:
        key=p.get(role)
        if not key:continue
        x=subject if role=='asset' else a.asset(c,key)
        ref=tags.get(x['sha'],{})
        if ref.get('usage') in ('停用', '商K' if p['line']=='BGO' else 'BGO') and p['line']!='小红书':fail('所选素材的业务线不匹配或已停用')
        if ref.get('usage')=='停用' or role=='asset' and ref.get('usage')=='辅助':fail('所选素材不可用')
        if role!='asset' and ref.get('action') and ref['action']!=p.get(role+'_action'):fail('所选角色动作与素材台账不一致')
    if p.get('reaction') and p.get('reaction2') and a.asset(c,p['reaction'])['sha']==a.asset(c,p['reaction2'])['sha']:fail('两个反应不能使用同一指纹的素材')
    if p['line']=='小红书':
        if p.get('reaction') or p.get('reaction2'):fail('单图不可带反应素材')
        profile(c,subject['sha'],p)
def allowed(c,z):
    if z['id']==TEST['sample']:fail('A级测试留样不能转作正式稿件')
    if z.get('legacy') or not z['still'] and not z['plan'].get('reaction'):fail('旧样品请先补齐反应和场景再另存')
    if get(c,'review').get(z['id'],{}).get('status') in ('淘汰','重做'):fail('审片退回，请先改版或完成复审')
    if z.get('imported') and get(c,'review').get(z['id'],{}).get('status')!='通过':fail('W2 内部样品请先完成审片通过登记')
    validate_sources(c,z['plan'],a.asset(c,z['plan']['asset']))
    clips=get(c,'clip')
    for k,f in z['sources'].items():
        tag=clips.get(f['sha'],{})
        if tag.get('usage')=='停用' or not z['still'] and tag.get('usage') in ('BGO','商K') and tag.get('usage')!=z['plan']['line']:fail('素材适用范围已变化，请重新核对')
        if tag.get('start') or tag.get('end'):
            begin,end=tag.get('start') or 0,tag.get('end') or f['duration']
            left,right=(z['edit']['start'],z['edit']['start']+z['edit']['length']) if k=='主体' else f.get('window',[0,f['duration']])
            if left<begin-.001 or right>end+.005:fail('样品不符合最新可用时段，请改版后再锁定或备稿')
def is_test(mid,sha):
    return mid==TEST['mid'] and sha==TEST['sha']
def validate_copy(platform,title,body,tags):
    if platform!='douyin':return
    text=' '.join([title,body,*[str(t) for t in tags]])
    if re.search(r'评论区|评论.{0,4}(?:留下|回复|联系)|私信|加微|微信号|联系方式|(?:vx|V信)\s*[:：]|(?<!\d)1[3-9]\d{9}(?!\d)',text,re.I):
        fail('抖音稿件请移除评论、私信引导和联系方式')
def validate_version(snap,live):
    if snap.get('platform')=='douyin':
        validate_copy(snap.get('platform'),snap.get('title',''),snap.get('body',''),snap.get('hashtags',[]))
    if snap.get('package_id')==TEST['package']:fail('A级验收稿已隔离，不可确认、排程或执行')
    if live and snap.get('platform')=='xhs' and snap.get('media_sha256'):
        with a.db() as c:live_profile(c,snap['media_sha256'],snap)
def level(f):
    log=a.ff(['-nostats','-i',str(f),'-vn','-af','volumedetect','-f','null','-'],limit=18,probe=True)
    v=re.search(r'mean_volume:\s*([-\d.]+) dB',log)
    return float(v.group(1)) if v else None
