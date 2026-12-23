"""F30 · local BGO scripts. No publishing, gate changes or edits to media."""
from functools import lru_cache
from pathlib import Path
import hashlib,json,re
from story_api import fail
import line_script26 as director
import line_match27 as matcher

@lru_cache(None)
def dataset(key):
    return json.loads(Path(__file__).with_name('bgo30_'+key+'.json').read_text('utf8'))

def build(seed):
    from line_maker import enrich,EMOTION_MOOD
    actors=seed['actors']
    if not seed['enabled'] or len(actors) not in (1,2):
        fail('群像模板尚未开放，禁止自动转单人')
    dual=len(actors)==2
    forms=director.FORMS
    role=actors[:]
    emotion=[director.E[i] for i in seed['emotions']]
    short=seed['lines'][:]
    speech=seed['speech']
    choice=(0 if seed['genre']=='闺蜜互动' else 1) if dual else 2
    z=enrich(dict(title=seed['title'],parts=short,body=seed['caption'],action=emotion[0],
       mood=EMOTION_MOOD[emotion[0]],partner_action=emotion[1] if dual else '',
       partner_mood=EMOTION_MOOD[emotion[1]] if dual else '',
       meme=seed['genre'],source='F30-local',key=seed['id'],dialogue='双人补刀' if dual else '单人兼容'))
    props=dict(form=forms[choice],actors=role,style=seed['style'],relation='排练搭档' if dual else '独立视角',
       reason=seed['genre']+'，'+seed['emotion'],interaction=dual,speech=speech,
       actions=[['转头憋笑','垂头停顿','停住发愣','随节拍摆动'][i] for i in seed['emotions']] if dual else
               ['交代场景',['转头憋笑','垂头停顿','停住发愣','随节拍摆动'][seed['emotions'][0]]],
       cue='接话')
    director.direct(z,props)
    if z['direction']['uncertain']:fail('F30 角色设置不完整')
    z['story30']=dict(id=seed['id'],genre=seed['genre'],tone=seed['style'],source=seed['source'],
        emotion=seed['emotion'],fx_actor=seed['fx_actor'],topics=seed['topics'][:])
    return z

# F31: one contract for model, local and replacement copy.
SOURCES=('真实动物',)
NAMES=dict(genre='类型',tone='语气',source='角色来源',emotion='情绪变化',fx_actor='音效归属',topics='话题')
def genres():
    return tuple(dict.fromkeys(s['genre'] for s in dataset('seeds') if s['enabled']))

def _word(value,limit):
    value=value.strip() if isinstance(value,str) else ''
    return value if re.fullmatch('[\u3400-\u9fffA-Za-z0-9、]{1,'+str(limit)+'}',value) else ''

def contract(z,raw,direction=None):
    """Return (story, problems). Missing facts are reported, never guessed."""
    if not isinstance(raw,dict):return None,['剧本信息缺失']
    p=z.get('direction') or {};issues=[]
    asked=direction if isinstance(direction,dict) else p
    story=dict(id=str(raw.get('id') or '')[:40])
    for key,limit in (('genre',8),('tone',12),('source',8),('emotion',16)):
        story[key]=_word(raw.get(key),limit)
        if not story[key]:issues.append('缺少'+NAMES[key])
    if story['genre'] and story['genre'] not in genres():issues.append('类型未开放：'+story['genre'])
    if story['source'] and story['source'] not in SOURCES:issues.append('角色来源暂无可用素材：'+story['source'])
    actor=raw.get('fx_actor')
    story['fx_actor']=actor
    if type(actor) is not int or not 0<=actor<p.get('count',0):issues.append('音效归属未指向实际出场角色')
    topics=raw.get('topics')
    topics=[_word(v,12) for v in topics] if isinstance(topics,list) else []
    story['topics']=topics
    if not 3<=len(topics)<=6 or not all(topics) or len(set(topics))!=len(topics):issues.append('话题须为 3 至 6 个不重复短词')
    if not p or p.get('uncertain'):issues.append('角色关系或出场人数不明确')
    if asked.get('speech') not in ('拟人','反应','旁白') or asked.get('speech')!=p.get('speech'):issues.append('声音方式与剧本形式不一致')
    return story,issues

def fingerprint(z):
    body={k:z.get(k) for k in ('title','parts','body','direction','action','partner_action','dialogue')}
    body['story30']={k:v for k,v in (z.get('story30') or {}).items() if k!='id'}
    return hashlib.sha256(json.dumps(body,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def seal(z):
    """Bind a validated model script to its exact words, roles and timing."""
    z['story30']=dict(z['story30'],id='')
    z['story30']['id']=z['key']='MODEL-'+fingerprint(z)[:16]
    return z

def origin(t,kind,reason=''):
    """Record where the copy came from separately from the character source."""
    old=t.get('copy_origin')
    if old:t.setdefault('copy_history',[]).append(old)
    z=t['copy']
    t['copy_origin']=dict(kind=kind,reason=str(reason)[:240],rev=(old or {}).get('rev',0)+1,
        story=(z.get('story30') or {}).get('id') or str(z.get('key','')),fingerprint=fingerprint(z),story_bound=bool(z.get('story30')),title=z.get('title',''),parts=list(z.get('parts',[])))

def pool():
    return [build(seed) for seed in dataset('seeds') if seed['enabled']]

def options(board):
    return pool() if board=='BGO' else director.candidates(board)

def eligible(t,x):
    story=t['copy'].get('story30')
    if not story:return True
    meta=dataset('cast').get(x['sha'],{})
    return (meta.get('source')==story['source'] and meta.get('status')=='候选'
        and meta.get('scope')==x.get('scope') and matcher.eligible(x,t)
        and x.get('role')=='绿幕' and x.get('kind')=='视频')

def guard(t):
    z=t['copy']
    spec=z.get('story30')
    made=t.get('copy_origin')
    if made and t['board']=='BGO' and t['platform']=='dy':
        if made['story_bound'] and not spec:fail('BGO 剧本信息丢失，请重新生成')
        if made['fingerprint']!=fingerprint(z):fail('文案版本与来源记录不一致，请重新生成')
    if not spec and z.get('source')!='F30-local' and not str(z.get('key','')).startswith('BGO30-'):return
    if not spec or t['board']!='BGO' or t['platform']!='dy':
        fail('F30 种子只供抖音 BGO 使用')
    if str(spec['id']).startswith('MODEL-'):
        if spec['id']!='MODEL-'+fingerprint(z)[:16] or contract(z,spec)[1]:
            fail('模型剧本、角色或台词已改变，请重新生成分镜')
        expected=z
    else:
        seed=next((v for v in dataset('seeds') if v['id']==spec['id']),None)
        if not seed:fail('找不到原始 BGO 剧本')
        expected=build(seed)
    if any(z.get(key)!=expected[key] for key in ('key','title','parts','body','direction','story30','action','partner_action')):
        fail('剧本、角色或台词已改变，请重新生成分镜')
    for layer in t.get('layers',[])[1:]:
        if not eligible(t,layer) or layer.get('cast_source')!=spec['source']:
            fail('角色来源、情绪或授权不符，禁止混用')
