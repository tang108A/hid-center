"""F27. Rank only eligible assets from the current branch. Never infer rights or identity."""
from pathlib import Path
from functools import lru_cache
import json,re
import line_assets as b
import line_preflight as pf
from story_api import fail

@lru_cache(maxsize=1)
def reviewed():
    return json.loads(Path(__file__).with_name('scene27.json').read_text('utf8'))
def eligible(x,t):
    return x.get('rights')=='已核对' and b.PLAT[t['platform']] in x.get('usage','') and bool(x.get('proof')) and x.get('quality') not in ('blocked','review')
def themes(t):
    z=t.get('copy',{});words=' '.join([z.get('title',''),z.get('body',''),*z.get('parts',[]),*t.get('script',{}).get('actions',[])])
    return {a for a,words_re in [('排练','跳|舞|步|排练|领舞|腿|数拍|踩|彩排|八拍|转身'),('灯光','灯|舞台|演出|上台|台下|候场'),('包房','包厢|话筒|点歌|歌词|原唱|麦|高音|合声|和声|歌|值班|交班'),('桌面','水|杯|桌|茶|整理|收好|安静'),('收工','熄|散场|结束|离开|收工|下班'),('互动','搭档|队友|新人|领队|我们|同事|排队|大家')] if re.search(words_re,words)}
def rank(t,x,role,idx=0):
    opts=reviewed().get(x['sha'],{})
    pics=pf.library().get(x['sha'],{}).get('image',{}).get('matches') or []
    score=0;why=[]
    def add(n,msg):
        nonlocal score
        score+=n;why.append(msg)
    if eligible(x,t):add(30,'平台授权已登记')
    if role=='底图':
        if t['platform']=='xhs':
            if x['sha']==t.get('auto',{}).get('context_sha'):add(9,'按配文场景选择原图')
            if x.get('_profile_ok'):add(80,'人物已核实')
            return score,why
        tags=set(opts.get('tags',[]));need=themes(t)
        if opts.get('avoid'):return None
        if pics and pics[0]['label'] in ('手机截图','文字海报') and not tags:return None
        if tags:add(3,opts['description'])
        common=tags & need
        if common:add(sum({'排练':24,'包房':16,'收工':11,'灯光':10,'互动':8,'桌面':16}.get(q,6) for q in common),'命中'+'、'.join(sorted(common)))
        if t['board']=='商务KTV' and '包房' not in tags and '包房' in need: add(-8,'缺包房全景')
        if x['kind']=='视频':add(3,'动态实景')
        if x.get('h',0)>x.get('w',0):add(2,'竖幅')
        if x['sha']==t.get('auto',{}).get('context_sha'):add(2,'文案参考帧')
    else:
        name=x['name']
        if re.search('手榴弹|炸弹|枪击|枪战|暴力|血腥|警铃|字幕|采访|拼接|合集|主持人',name):return None
        if re.search('[猫狗犬兔鼠鸭鹅猴熊鸟猪狐虎鸡]',name):add(10,'单主体动物候选')
        if pics and pics[0]['label']=='动物':add(3,'前景识别为动物')
        if re.search('跳舞|舞蹈|韵律|扭|节奏|摇摆',name) and '排练' in themes(t):add(14,'舞蹈动作')
        if re.search('疑惑|发呆|惊讶|震惊|目瞪|huh',name,re.I) and t.get('script',{}).get('form')=='双人冲突反差':add(8,'反差反应')
        if re.search('微笑|委屈|温柔|深情|捂脸',name) and t.get('script',{}).get('form')=='双人情感剧':add(11,'情绪递进')
    return score,why
def pick(c,t,options,bucket,role,excluded=(),idx=0):
    skip=set(excluded)
    history=b.meta(c,'f27_recent',{})
    recent=history.get(bucket,[])[:5];ranked={}
    for x in options:
        if x['sha'] in skip or x.get('quality') in ('blocked','review') or x['sha'] in ranked:continue
        result=rank(t,x,role,idx)
        if result is None:continue
        n,why=result
        if x['sha'] in recent:n-=[12,7,4,2,1][recent.index(x['sha'])]
        ranked[x['sha']]=(n,why,x)
    if not ranked:return None
    n,why,best=max(ranked.values(),key=lambda r:(r[0],r[2]['sha']))
    history[bucket]=[best['sha']]+[k for k in recent if k!=best['sha']][:4]
    b.setmeta(c,'f27_recent',history)
    t.setdefault('matching',[]).append(dict(role=role,sha=best['sha'],name=best['name'],score=n,reasons=why,candidates=len(ranked)))
    t['match_notes'].append(role+' · '+str(len(ranked))+' 份去重候选 · '+'，'.join(why or ['同类素材']))
    return best
