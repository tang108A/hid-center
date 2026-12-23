"""F27 XHS. Bind copy to pixels and keep fictional tags out of verified profiles."""
import random,re,json
from pathlib import Path
from story_api import fail
TOPICS=['深圳福田旅游','深圳地陪','广州旅游','广州地陪','深圳南山游玩']
SCENES=json.loads(Path(__file__).with_name('photos27.json').read_text('utf8'))
def valid(tags):
    return isinstance(tags,list) and len(tags)==2 and all(isinstance(s,str) for s in tags) and bool(re.fullmatch(r'身高(?:16[5-9]|17[0-5])',tags[0]) and re.fullmatch(r'兴趣 [\u3400-\u9fffA-Za-z]{1,8}',tags[1]))
def labels(height,hobby):
    a=['身高'+str(height),'兴趣 '+str(hobby or '').strip()]
    if not valid(a):fail('第一条须为身高165至身高175，第二条为兴趣加爱好，两条均不带标点')
    return a
def acceptable(body):
    return 50<=len(body.strip())<=70 and not re.search(r'[#＃@\n]|身高|联系方式|私信',body)
def assign(t,x,p,ok):
    h=str(p.get('height','')) if ok else ''
    hobby=p.get('hobby','') if ok else ''
    t['example']=not (ok and valid(['身高'+h,'兴趣 '+str(hobby)]))
    if not re.fullmatch(r'16[5-9]|17[0-5]',h):h=str(random.randint(165,175))
    if not re.fullmatch(r'[\u3400-\u9fffA-Za-z]{1,8}',hobby or ''):hobby=random.choice(['高尔夫','钢琴','徒步','摄影','游泳','旅行'])
    t.update(tags=labels(h,hobby),coords=[[.68,.30],[.27,.68]],hashtags=TOPICS.copy(),note_rule='F27')
    auto=t.get('auto',{})
    if not auto.get('enabled'):return
    t.pop('caption_unverified',None)
    info=SCENES.get(x['sha'])
    z=t['copy']
    if auto.get('scene_aligned') and auto.get('ai',{}).get('status')=='ready' and acceptable(z['body']) and len(z['title'])<=20:
        t['caption_basis']='模型按所选照片描述生成'
    else:
        if not info:
            z.update(body='旅途中我喜欢给照片留一点空白，先看看人物的神情，再慢慢看向身后的风景。把这一刻存下来，以后翻到还会想起当时的心情。',source='xhs_independent_builtin')
            t['caption_basis']='未识别到具体场景，仅供内部试排'
            t['caption_unverified']=True
            auto['ai_bundle']={};auto.pop('storyboard_review',None)
            return
        z.update(title=info[0],body=info[1]+info[2],parts=[info[1][:12],info[2][:12]],source='photo-caption-f27')
        auto['ai_bundle']={};auto.pop('storyboard_review',None)
        t['caption_basis']='按当前图片指纹匹配已看图编写的配文'
        import line_maker,line_agents
        line_maker.checkcopy(z)
        if not line_agents.copy_agent(t['board'],'xhs',z)['approved']:fail('按图改写的正文未通过检查')
        t['timeline']=line_maker.timeline(t)
    t['caption_sha']=x['sha']
