"""Three deterministic passes: script, shot plan and checks. Never sends media."""
from pathlib import Path
import re,random,uuid,hashlib,os,shutil,json,subprocess
from PIL import Image,ImageStat
import line_assets as b
import line_audio as audio
import story_api as a
from story_api import fail,pack,now,ff,probe,safe_text,digest
# Distinct setups, each with a line-specific payoff. Keep platform drafts separate.
seeds={
'BGO':"""上台前的暗号|领队刚举起手|全组先笑了|女孩接住了节拍|我也跟着跳了|我们把紧张跳没了|她比我先数完八拍|台下也跟着打拍子|新人这次没看提示|我差点忘了放下手|站在最后的先动了|她把手势还给了我|跳舞
候场的小插曲|女孩说自己不紧张|手里攥着两张流程表|鞋带又系了第三遍|我递水她递回瓶盖|她把开场词又念了一遍|我也跟着深呼吸|她一直在找手机|我才发现我更紧张|下一秒她站到了最前面|音乐一响她就笑了|还在给我打气|等待
排练室的镜子|领队说最后练一遍|镜子都快听会了|女孩默默打开了录像|我又站回第一排|音响却先没电了|全组连方向都一样了|有人已经喊了三次好|大家都把包放下了|这次轮到我抢拍|她又纠正了我的手势|我们练到了关灯|跳舞
一条集合通知|集合时间发到群里|先收到一排表情|领队才发现没发地点|我自己忘了点发送|最先回复的还在路上|新人已经到了门口|下一句又问几点|女孩把闹钟截图发来|我把置顶又看了一遍|有人发来了昨天的地址|大家一起提醒我带钥匙|看手机
灯光亮起来|舞台灯刚好亮了|我终于认出了第一排|她把动作放慢了一拍|台下的我忘了眨眼|领队还在跟着数拍子|女孩给台下一个手势|我才发现站反了方向|全组齐刷刷转身|彩排的小失误不见了|连摄影师都跟着晃|这一拍我们等了一整晚|跳舞
谁的水杯|女孩问谁拿了水杯|桌上忽然多了三个|我往自己手上一看|领队举起同款的杯子|她的杯子还在包里|全组一起回头了|我才想起放在后台|我指着她另一只手|她说杯盖先找到了|一人举起一个保温杯|原来大家都贴了名字|寻找
新人第一天|新人跟着领队走了一圈|最后带我找到了出口|回头给我画了一张图|她先记住了所有名字|我还在想怎么介绍自己|她先教会我用新耳返|她最先找到自己的位置|排练室里少了份拘谨|我忘了自己刚才说到哪|我多了个提醒我喝水的人|她给门口贴了张便签|点头
手里的流程表|领队刚说流程没变|手里的表又多了一页|我看到了新的备注|女孩举手提醒我翻面|开场音乐换了个版本|全组同时掏出手机|她已经画好了新站位|我把旧版叠成纸飞机|我又看了一眼时间|新人拿出了第三版|连笔都换了三支|惊讶
收工以后|领队说今晚一定早睡|回家又看起了彩排|我在群里发完了明天安排|女孩发来一段练习视频|手机亮起了新消息|我才想起耳返还没收|我又把拍子数了一遍|大家开始复盘开场|我把明天的闹钟调好|回程路上还在哼副歌|我跟最后一盏灯说晚安|松口气
一段谢幕|女孩向台下鞠了个躬|我在角落里拼命鼓掌|领队终于把肩放松了|她还没走下台就笑了|第一声掌声来自后台|我差点跟着鞠了一躬|最安静的同事喊得最响|摄影师放下了相机|全组在侧台互相击掌|我把这一刻留在了心里|她又回头看了一眼|鼓掌""",
'商务KTV':"""最后一首歌|客人说这是最后一首|身体却还跟着节奏走|点歌屏上又排了三首|前奏响起大家又坐下了|话筒转了一圈回到原点|我看了一眼歌单长度|队长还没来得及收话筒|有人已经点了安可|副歌被大家唱了两遍|门口的人又回来了|合唱才刚刚开始|跳舞
包房里的温度|包房空调又调了一度|队长在门口停住了|遥控器传到了另一头|刚穿上外套又脱下了|两边同时说正好|我把风口往上挪了一点|有人给遥控器留了座位|我先看了看坐在风口的人|终于没人再找我了|我把遥控器放回桌面|大家开始讨论坐哪里|忙碌
找话筒|客人问另一支话筒呢|队长低头看了看自己|原来正在给人伴唱|它在沙发缝里露了个头|拿着它的人也在找|我听见门口传来歌声|最安静的朋友举起了手|我把音量先调低了|它和遥控器坐在一起|灯一亮大家都看到了|歌唱完它又回来了|寻找
点歌屏的小秘密|客人说不知道唱什么|手指却没停下来|收藏里全是熟悉的名字|点歌屏翻了好几页|队长刚好听见他在哼歌|下一秒点了首老歌|大家各自推荐了一首|他给每个人都点了一首|原来在等朋友先开口|我刚好猜中了第一首|歌单排到了下一屏|看手机
包房门口|队长刚准备走出包房|客人又想起了歌名|门边的人开始合唱|另一头举起了话筒|我又回头数了一遍杯子|客人问下一首是谁的|一声谢谢让我笑了|灯光正好暗了下来|前奏把我留在了门口|同事刚好送来了水|我听见有人喊切歌|探头
听歌的默契|客人刚唱完第一句|队长已经开始鼓掌|我下意识接了下一句|包房突然变得很安静|有人悄悄调高了伴奏|坐在角落的人开始打拍子|原唱被大家一起关掉了|我把脚步放轻了|话筒递给了身边的朋友|朋友们同时亮起了手机|连门外都有人跟唱|鼓掌
果盘刚上桌|果盘刚摆好|客人又举手要一份|队长又去拿小叉子|大家先给它拍了照|最后一块西瓜有人留着|客人给朋友递了纸巾|我把桌面又收拾了一圈|歌声停了一小会儿|我突然想起少放一把叉子|桌上多了一个空盘子|位置又往中间挪了一点|忙碌
换一间包房|客人想换一间包房|队长先看了看歌单|我抱着外套跟着转弯|大家一起确认了房间号|人到了歌还留在原地|我又折回去拿了充电线|同事帮忙把水杯送过来|有人问能不能接着唱|换好之后又选了同一首|走在最前面的带错了路|我看着门牌再确认一遍|张望
包房突然安静|话筒突然没了声音|队长马上起身查看|大家却没停下合唱|我找到了静音键|另一支话筒派上用场|同事递来了备用电池|客人笑着改成了清唱|我看了眼音量旋钮|伴奏里传来了掌声|换好电池刚好赶上副歌|大家开始给他打拍子|惊讶
收尾的清单|客人离开包房以后|队长又巡了一圈|我在角落里发现一把伞|最后一首还在脑海里转|同事把遗落的围巾收好|我把话筒放回了原位|点歌屏终于清空了|终于可以坐下来喝口水|桌面一点点空了下来|我又核对了一遍清单|最后一束灯光熄了|松口气"""}
FALLBACK_DUAL={
'BGO':[
    '领队说只再练一遍|这话我熟|第八遍了姐妹|无语-呆滞-破防|笑-憋笑-吃瓜',
    '临上台发现站位又改|我刚背熟|你背的上版|哭-委屈-难受|笑-憋笑-吃瓜',
    '新人终于跟上八拍|这遍真齐了|我泪没白流|笑-憋笑-吃瓜|手舞足蹈',
    '收工路上还在踩点|腿停不下来|马路成舞台|手舞足蹈|笑-憋笑-吃瓜'],
'商务KTV':[
    '点歌屏突然卡住|又装没反应|它也想下班|无语-呆滞-破防|笑-憋笑-吃瓜',
    '最后一首又续三首|我信了三次|歌单骗你了|哭-委屈-难受|笑-憋笑-吃瓜',
    '点歌屏终于恢复|它终于醒了|你也该醒了|笑-憋笑-吃瓜|手舞足蹈',
    '最后一首歌放完|真结束了|你先别点屏|手舞足蹈|笑-憋笑-吃瓜']}
mood={'跳舞':'欢快','等待':'紧张','寻找':'着急','探头':'好奇','松口气':'放松','鼓掌':'欣喜','看手机':'疑惑','惊讶':'意外','忙碌':'着急','张望':'好奇','点头':'认同'}
memes={'跳舞':'反差踩点','等待':'嘴硬等待','寻找':'转身忘物','探头':'好奇偷看','松口气':'收工反转','鼓掌':'捧场反差','看手机':'消息反转','惊讶':'突发反转','忙碌':'忙中出错','张望':'好奇回头','点头':'新人反差'}
LEGACY_EMOTIONS={
    '跳舞':'手舞足蹈','鼓掌':'笑-憋笑-吃瓜','松口气':'笑-憋笑-吃瓜','点头':'笑-憋笑-吃瓜',
    '等待':'无语-呆滞-破防','寻找':'无语-呆滞-破防','探头':'无语-呆滞-破防','看手机':'无语-呆滞-破防',
    '惊讶':'无语-呆滞-破防','忙碌':'无语-呆滞-破防','张望':'无语-呆滞-破防',
}
EMOTION_MOOD={
    '笑-憋笑-吃瓜':'憋笑','哭-委屈-难受':'委屈',
    '无语-呆滞-破防':'无语','手舞足蹈':'欢快',
}
GREEN_SIZES={'小':(250,340),'中':(310,430),'大':(360,500)}
def enrich(z):
    z['action']=LEGACY_EMOTIONS.get(z.get('action',''),z.get('action',''))
    z.setdefault('meme','情绪反差')
    z['reaction_type']='通用绿幕'
    z.setdefault('pace','短停再接')
    z.setdefault('dialogue','单人兼容')
    if z['dialogue']=='双人补刀':
        z['partner_action']=LEGACY_EMOTIONS.get(z.get('partner_action',''),z.get('partner_action','')) or '笑-憋笑-吃瓜'
        z['mood']=z.get('mood') or EMOTION_MOOD.get(z['action'],'无语')
        z['partner_mood']=z.get('partner_mood') or EMOTION_MOOD.get(z['partner_action'],'憋笑')
    else:
        z.setdefault('partner_action','');z.setdefault('partner_mood','')
    return z

def external_scripts(board,plat):
    result=[]
    folder=b.COPY.get(board)
    if not folder or not folder.is_dir():return result
    paths=sorted(folder.glob('*_双角色话术_*.txt'));dual=bool(paths)
    if not paths:
        paths=sorted(folder.glob('*_四情绪话术_*.txt'))
    if not paths:
        paths=[p for p in sorted(folder.glob('*.txt')) if (board=='商务KTV')==('KTV' in p.name.upper() or '商务' in p.name)]
    for p in paths:
        for line in p.read_text('utf-8-sig').splitlines():
            cells=[x.strip() for x in line.split('|')]
            if dual and len(cells)==5:
                title,one,two,act,partner=cells
                emotion=EMOTION_MOOD.get(act,'无语');partner_mood=EMOTION_MOOD.get(partner,'憋笑')
                z=dict(title=title[:32],body='我：'+one+'；姐妹：'+two+'。',parts=[one,two],mood=emotion,action=act,
                       dialogue='双人补刀',partner_action=partner,partner_mood=partner_mood,
                       theme=p.stem,pace='短停再接',key='文件:'+p.name+':'+str(len(result)+1),source=str(p))
            else:
                if len(cells)==4:one,two,emotion,act=cells;title=board+'｜'+two
                elif len(cells)==5:title,one,two,emotion,act=cells
                else:continue
                z=dict(title=title[:32],body=one+'，'+two+'。',parts=[one,two],mood=emotion,action=act,theme=p.stem,pace='短停再接',key='文件:'+p.name+':'+str(len(result)+1),source=str(p))
            result.append(enrich(z))
    return result

def scripts(board,plat,wb):
    result=external_scripts(board,plat)
    if result:return result
    for i,line in enumerate(FALLBACK_DUAL.get(board,[])):
        title,one,two,act,partner=line.split('|')
        result.append(enrich(dict(title=title,body='我：'+one+'；姐妹：'+two+'。',parts=[one,two],
                                  mood=EMOTION_MOOD[act],action=act,dialogue='双人补刀',
                                  partner_action=partner,partner_mood=EMOTION_MOOD[partner],
                                  theme=title,pace='短停再接',key='dual-fallback-'+str(i+1))))
    if result:return result
    for i,line in enumerate(seeds.get(board,'').splitlines()):
        theme,one,*ends,act=line.split('|')
        assert len(ends)==10,(i,len(ends))
        for j,two in enumerate(ends):
            title=(theme if plat=='dy' else ('今日小记' if board=='BGO' else '包房手记'))+'｜'+two
            body=one+'，'+two+'。'+('虚构演绎，仅供娱乐。' if plat=='dy' else ('写下这个候场小片段。' if board=='BGO' else '记下一段包房日常。')+'情景演绎。')
            result.append(enrich(dict(title=title[:32],body=body,parts=[one,two],mood=mood[act],action=act,theme=theme,pace='前轻后重' if i%2 else '短停再接',key=f'{i+1}-{j+1}')))
    # Legacy single-role seeds remain readable only when no dual fallback exists.
    return result
def xhs_scripts():
    """Independent Xiaohongshu copy; never reads Douyin business scripts."""
    rows = [
        ('窗边的光线刚刚好', '窗边的光慢慢移过来', '把这一刻收进今天的图文里', '温和', '点头'),
        ('给忙碌的一天留点空白', '给忙碌留一点空白', '也让画面保留自然的呼吸感', '放松', '等待'),
        ('翻到今天这一页', '翻到今天这一页', '记下一件平凡但值得保留的小事', '温和', '看手机'),
        ('风经过的时候', '窗帘轻轻动了一下', '画面里多了一点柔软的动态', '放松', '点头'),
        ('今日份好心情', '先整理好自己的节奏', '再把喜欢的画面分享出来', '欢快', '跳舞'),
        ('生活里的小发现', '换个角度重新看了一遍', '原来细节也可以这么有趣', '好奇', '寻找'),
        ('把桌面和心情一起收好', '把桌面和思绪一起收好', '最后留下一张干净的照片', '放松', '忙碌'),
        ('留住今天这一刻', '没有复杂的情节和承诺', '只记录一个轻松自然的瞬间', '温和', '鼓掌'),
    ]
    return [enrich(dict(title=title, body=one + '，' + two + '。', parts=[one, two],
                        mood=mood, action=action, pace='短停再接', meme='生活切片',
                        reaction_type='通用绿幕', key='xhs-' + str(i + 1),
                        source='xhs_independent_builtin'))
            for i, (title, one, two, mood, action) in enumerate(rows)]


def timeline(t):
    if t.get('script'):
        from line_script26 import timeline as scripted
        return scripted(t)
    z=t['copy'];sp=t.get('split',2.3);length=t.get('length',5.5)
    if not 4<=length<=7 or not .9<=sp<=length-.9:fail('片长应为 4 到 7 秒，分段点两侧至少留 0.9 秒')
    if z.get('dialogue')=='双人补刀':
        return [
            dict(at=0,seconds=round(sp-.18,2),pause=.18,mood=z['mood'],text='我：'+z['parts'][0],emphasis=z['parts'][0][-4:],
                 need=t['board']+'底图＋通用绿幕／我／'+z['action'],position='左下',audio_need='底图静音；仅保留“我”绿幕自带音效',role='我'),
            dict(at=sp,seconds=round(length-sp,2),pause=0,mood=z['partner_mood'],text='姐妹：'+z['parts'][1],emphasis=z['parts'][1][-4:],
                 need='通用绿幕／姐妹／'+z['partner_action'],position='右下',audio_need='只保留“姐妹”绿幕自带音效，与前段分时播放',role='姐妹',meme=z.get('meme','情绪反差'))]
    return [dict(at=0,seconds=round(sp-.18,2),pause=.18,mood='铺垫',text=z['parts'][0],emphasis=z['parts'][0][-4:],need=t['board']+'底图',position='下方',audio_need='底图原声强制静音'),dict(at=sp,seconds=round(length-sp,2),pause=0,mood=z['mood'],text=z['parts'][1],emphasis=z['parts'][1][-4:],need='通用绿幕／'+z['action'],position='下方',audio_need='仅保留绿幕自带音效，不配BGM或独立配音',meme=z.get('meme','情绪反差'))]
def checkcopy(z):
    enrich(z)
    if any(not isinstance(z.get(k),str) or not z[k].strip() or len(z[k])>n for k,n in dict(title=32,body=480,mood=12,action=14,pace=22,meme=20,reaction_type=12,dialogue=12).items()):fail('标题、正文、梗类型、情绪、动作、对话结构或节奏为空或过长')
    if z['reaction_type']!='通用绿幕' or z['action'] not in b.EMOTIONS:fail('绿幕情绪仅支持：'+'、'.join(b.EMOTIONS))
    if z['dialogue'] not in ('双人补刀','单人兼容'):fail('对话结构仅支持双人补刀或旧稿单人兼容')
    dual=z['dialogue']=='双人补刀'
    if dual and (z.get('partner_action') not in b.EMOTIONS or not isinstance(z.get('partner_mood'),str) or not z['partner_mood'].strip() or len(z['partner_mood'])>12):fail('姐妹情绪或情绪短标签无效')
    if not isinstance(z.get('parts'),list) or len(z['parts'])!=2 or any(not isinstance(x,str) or not x.strip() or len(x)>(7 if dual else 16) or '\n' in x for x in z['parts']):fail('双角色台词每句须为 1 至 7 字；旧稿每段至多 16 字')
    if dual and z['parts'][0]==z['parts'][1]:fail('我和姐妹的台词不能重复，第二句必须补刀递进')
    s=' '.join([z['title'],z['body'],*z['parts']])
    safe_text(s,{})
    if re.search(r'(?:稳赚|承诺收益|全网第一|必火|包过|百分百|绝对有效|[。？！、，]{3,}|加我|联系方式|评论.{0,4}联系)',s):fail('文案有敏感词、过度承诺或重复标点')
def labels(height='',alias='',hobby=''):
    if not re.fullmatch(r'1\d\d|2[0-2]\d',height) or not re.fullmatch('[\u3400-\u9fffA-Za-z]{1,8}',alias):fail('请核对三位身高与无标点艺名')
    if hobby and not re.fullmatch('[\u3400-\u9fffA-Za-z]{1,8}',hobby):fail('兴趣限中文或字母，不要标点')
    safe_text(alias+hobby,{})
    return ['身高 '+height+' '+alias]+([random.choice(['爱好 ','兴趣 '])+hobby] if hobby else [])
def end(t,z):return min(t['length'],round(z['at']+z['seconds'],3))
def subject_bounds(data,side=96):
    """Return a padded subject box in normalized coordinates from RGB green-screen frames."""
    size=side*side*3;boxes=[]
    for offset in range(0,len(data)-size+1,size):
        frame=data[offset:offset+size];mask=bytearray(side*side)
        for p in range(0,size,3):
            r,g,bl=frame[p:p+3]
            green=g>50 and g>r*1.22 and g>bl*1.22 and g-max(r,bl)>20
            if not green and max(r,g,bl)>24:mask[p//3]=1
        seen=bytearray(side*side);components=[]
        for start in range(side*side):
            if not mask[start] or seen[start]:continue
            seen[start]=1;stack=[start];count=0;left=side;top=side;right=bottom=0
            while stack:
                pixel=stack.pop();x=pixel%side;y=pixel//side;count+=1
                left=min(left,x);right=max(right,x);top=min(top,y);bottom=max(bottom,y)
                for neighbor in ((pixel-1 if x else -1),(pixel+1 if x<side-1 else -1),(pixel-side if y else -1),(pixel+side if y<side-1 else -1)):
                    if neighbor>=0 and mask[neighbor] and not seen[neighbor]:seen[neighbor]=1;stack.append(neighbor)
            if count>=12:components.append((count,left,top,right,bottom))
        if components:
            _,left,top,right,bottom=max(components)
            boxes.append((left,top,right,bottom))
    if not boxes:return None
    # Use the middle frame's typical position instead of the union of a moving trajectory.
    # A union would keep all travel whitespace and make the actual character too small.
    left=sorted(x[0] for x in boxes)[len(boxes)//2];top=sorted(x[1] for x in boxes)[len(boxes)//2]
    right=sorted(x[2] for x in boxes)[len(boxes)//2];bottom=sorted(x[3] for x in boxes)[len(boxes)//2]
    pad_x=max(2,round((right-left+1)*.12));pad_y=max(2,round((bottom-top+1)*.10))
    left=max(0,left-pad_x);top=max(0,top-pad_y);right=min(side-1,right+pad_x);bottom=min(side-1,bottom+pad_y)
    return tuple(round(v,5) for v in (left/side,top/side,(right-left+1)/side,(bottom-top+1)/side))
CROP_CACHE={}
def roomy(frames,side):
    """Widen the typical box to hold the movement, unless that would leave the character tiny."""
    typical=subject_bounds(b''.join(frames),side)
    boxes=[v for v in (subject_bounds(f,side) for f in frames) if v]
    if not typical or not boxes:return typical
    x=min(v[0] for v in boxes);y=min(v[1] for v in boxes)
    w=max(v[0]+v[2] for v in boxes)-x;h=max(v[1]+v[3] for v in boxes)-y
    return (round(x,5),round(y,5),round(w,5),round(h,5)) if w*h<=typical[2]*typical[3]*2.2 else typical
def green_subject_crop(path,start=0,seconds=0):
    """Analyze frames from the part actually used; rendering falls back to the full frame on any failure."""
    try:
        st=path.stat();key=(str(path),st.st_size,st.st_mtime_ns,round(start,2),round(seconds,2))
        if key in CROP_CACHE:return CROP_CACHE[key]
        duration=float(probe(path).get('duration') or 0);side=96;frames=[]
        last=max(start,min(duration,start+seconds if seconds else duration)-.08);count=9 if seconds else 3
        for at in [start+(last-start)*i/(count-1) for i in range(count)]:
            run=subprocess.run([str(a.FF),'-nostdin','-hide_banner','-loglevel','error','-ss',f'{at:.3f}',
                                '-i',str(path),'-frames:v','1','-vf',f'scale={side}:{side}',
                                '-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True,timeout=15,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            if run.returncode==0 and len(run.stdout)>=side*side*3:frames.append(run.stdout[:side*side*3])
        result=(roomy(frames,side) if seconds else subject_bounds(b''.join(frames),side)) if frames else None
        CROP_CACHE[key]=result
        return result
    except Exception:
        return None


def green_padding(z):
    """Keep a real tail frame through the container's final timestamp, even without short-source padding."""
    source=float(z.get('source_seconds',z['seconds']))
    return max(0,float(z['seconds'])-source)+.12


def green_source_report(t):
    """Sample the actual clipped source; yellow/blank backgrounds are not valid green-screen assets."""
    reports=[];side=64
    for layer in t.get('layers',[]):
        if layer.get('role')!='绿幕':continue
        start=float(layer.get('start',0));seconds=float(layer.get('source_seconds',layer.get('seconds',0)))
        times=sorted(set(round(start+v,3) for v in (0,max(0,seconds*.5),max(0,seconds-.06))))
        green_ratios=[];subject_ratios=[];decoded=0
        for at in times:
            run=subprocess.run([str(a.FF),'-nostdin','-hide_banner','-loglevel','error','-ss',f'{at:.3f}',
                                '-i',str(layer['path']),'-frames:v','1','-vf',f'scale={side}:{side}',
                                '-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True,timeout=15,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            size=side*side*3
            if run.returncode or len(run.stdout)<size:continue
            decoded+=1;green=0;subject=0;frame=run.stdout[:size]
            for p in range(0,size,3):
                r,g,bl=frame[p:p+3]
                is_green=g>50 and g>r*1.22 and g>bl*1.22 and g-max(r,bl)>20
                if is_green:green+=1
                elif max(r,g,bl)>45:subject+=1
            green_ratios.append(green/(side*side));subject_ratios.append(subject/(side*side))
        reports.append(dict(label=layer.get('label',''),sha=layer.get('sha',''),decoded=decoded,expected=len(times),
                            green_ratios=[round(x,4) for x in green_ratios],subject_ratios=[round(x,4) for x in subject_ratios],
                            min_green_ratio=round(min(green_ratios),4) if green_ratios else 0,
                            min_subject_ratio=round(min(subject_ratios),4) if subject_ratios else 0))
    return reports


def render(t,seq):
    # Each input is read once. No stream_loop, no frozen reaction at the end.
    folder=b.OUT/'临时'/seq
    if not b.safe(folder):fail('临时目录异常')
    folder.mkdir(parents=True)
    try:
        output=folder/'out.mp4'
        scripted=bool(t.get('script'));overlap=.32 if scripted else 0
        bgo30=scripted and bool(t['copy'].get('story30')) and t.get('board')=='BGO' and t['platform']=='dy'
        spoken=[]
        if scripted:
            from line_script26 import synthesize,check,balance
            check(t)
            spoken=synthesize(t,folder)
            gain=balance(t,spoken)
        solo=None
        if scripted:
            from line_script26 import closeup
            solo=closeup(t)
        args=['-loglevel','error'];fx=[];voices=[];v='main';draw=[];crops=[]
        for i,z in enumerate(t['layers']):
            suffix=Path(z['path']).suffix.lower()
            if suffix in ('.png','.webp','.jpg','.jpeg'):args+=['-loop',1,'-framerate',25]
            elif not i and suffix=='.gif':args+=['-ignore_loop',0,'-stream_loop','-1']
            args+=['-ss',z['start'],'-t',round(z['seconds']+overlap,3),'-protocol_whitelist','file,pipe','-i',z['path']]
            at=z['at'];until=round(end(t,z)+overlap,3);role=z['role']
            source_seconds=float(z.get('source_seconds',z['seconds']))
            padding=green_padding(z) if role=='绿幕' and not scripted else 0
            if not i:
                fx+=['[0:v]setpts=PTS-STARTPTS,fps=25,format=yuv420p,scale=540:960:force_original_aspect_ratio=increase,crop=540:960,eq=saturation=0.96:brightness=-0.025,setsar=1[main]']
                if solo:
                    # The finished cut starts 0.32 s into this stream, because its tail is blended onto the head.
                    window=f"between(t,{solo[0]+.32-.004:.3f},{solo[1]+.32-.024:.3f})"
                    fx+=['[main]split=2[wide][near]','[near]scale=626:1114,crop=540:960:43:90,setsar=1[near2]',
                         f"[wide][near2]overlay=0:0:enable='{window}'[stage]"];v='stage'
            else:
                size=z.get('size','中') if role=='绿幕' else '中'
                scale,max_height=GREEN_SIZES.get(size,GREEN_SIZES['中']) if role=='绿幕' else (z['width'],320)
                if scripted:scale,max_height=(239,408) if t['script']['count']==2 else (350,490)
                key=',chromakey=0x00FF00:0.22:0.08,despill=type=green' if z['green'] else ''
                x='18' if z['side']=='左' else 'W-w-18' if z['side']=='右' else '(W-w)/2'
                y='H-h-128' if role=='绿幕' else '112' if role!='转场' else '425'
                if bgo30 and role=='绿幕':
                    # Leave the right-hand platform controls and bottom caption area clear.
                    dual=t['script']['count']==2
                    scale,max_height=(211,365) if dual else (344,420)
                    x='18' if z['side']=='左' else 'W-w-76' if z['side']=='右' else '(W-w)/2-15'
                    y='H-h-288'
                bounds=(green_subject_crop(Path(z['path']),float(z['start']),z['seconds']+overlap) if t.get('shots') else green_subject_crop(Path(z['path']))) if role=='绿幕' else None;crops.append(bounds)
                cut=f'crop=iw*{bounds[2]}:ih*{bounds[3]}:iw*{bounds[0]}:ih*{bounds[1]},' if bounds else ''
                if role=='绿幕' and solo:
                    # Same decoded clip in two framings: small in the shared shot, large in its own shot.
                    big_w,big_h,big_y=(344,420,'H-h-288') if bgo30 else (350,490,'H-h-128')
                    mine=z['label']==t['script']['actors'][1]
                    fx+=[f'[{i}:v]setpts=PTS-STARTPTS,{cut}fps=25,split=2[raw{i}][far{i}]' if mine else f'[{i}:v]setpts=PTS-STARTPTS,{cut}fps=25[raw{i}]']
                    looks=[('raw',scale,max_height,x,y,f"between(t,{at},{until})*not({window})")]
                    if mine:looks.append(('far',big_w,big_h,'(W-w)/2-15' if bgo30 else '(W-w)/2',big_y,window))
                    for tag,w,h,px,py,on in looks:
                        n=f'{tag}{i}'
                        fx+=[f'[{n}]scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1,format=yuva420p{key},eq=saturation=0.94:brightness=-0.02,split=2[fg{n}][sh{n}]',
                             f'[sh{n}]colorchannelmixer=rr=0:gg=0:bb=0:aa=0.22[shadow{n}]',
                             f"[{v}][shadow{n}]overlay=({px})+4:({py})+6:enable='{on}':eof_action=pass:repeatlast=0[tmp{n}]",
                             f"[tmp{n}][fg{n}]overlay={px}:{py}:enable='{on}':eof_action=pass:repeatlast=0[m{n}]"];v='m'+n
                    continue
                if role=='绿幕':
                    extend=f'tpad=stop_mode=clone:stop_duration={padding:.3f},' if padding else ''
                    fx+=[f'[{i}:v]setpts=PTS-STARTPTS,{cut}{extend}fps=25,scale={scale}:{max_height}:force_original_aspect_ratio=decrease,setsar=1,format=yuva420p{key},eq=saturation=0.94:brightness=-0.02,setpts=PTS+{at+(.32 if scripted and at else 0)}/TB,split=2[fg{i}][sh{i}]',
                         f'[sh{i}]colorchannelmixer=rr=0:gg=0:bb=0:aa=0.22[shadow{i}]',
                         f"[{v}][shadow{i}]overlay=({x})+4:({y})+6:enable='between(t,{at},{until})':eof_action=pass:repeatlast=0[tmp{i}]",
                         f"[tmp{i}][fg{i}]overlay={x}:{y}:enable='between(t,{at},{until})':eof_action=pass:repeatlast=0[m{i}]"]
                else:
                    fx+=[f'[{i}:v]setpts=PTS-STARTPTS,{cut}fps=25,scale={scale}:{max_height}:force_original_aspect_ratio=decrease,setsar=1,format=yuva420p{key},setpts=PTS+{at}/TB[r{i}]',
                        f"[{v}][r{i}]overlay={x}:{y}:enable='between(t,{at},{until})':eof_action=pass:repeatlast=0[m{i}]"]
                v='m'+str(i)
                if z['label'] and not scripted:
                    (folder/f'actor{i}.txt').write_text(z['label'],'utf8')
                    pos='24' if z['side']=='左' else 'w-tw-24' if z['side']=='右' else '(w-tw)/2'
                    draw.append(f"drawtext=fontfile=font.ttf:textfile=actor{i}.txt:expansion=none:fontsize=24:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=5:x={pos}:y=728:enable='between(t,{at},{until})'")
            if z['volume'] and z['audio']:
                audio_seconds=min(z['seconds'],float(z.get('audio_seconds',z['seconds'])))
                fx.append(f"[{i}:a:0]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,aresample=44100,asetpts=PTS-STARTPTS,atrim=duration={audio_seconds},volume={z['volume']/100:.3f},afade=t=in:d=0.14,afade=t=out:st={max(.01,audio_seconds-.15):.3f}:d=.14,adelay={round(at*1000)}:all=1,apad,atrim=duration={t['length']}[s{i}]".replace('d=.14','d=0.14'))
                voices.append(f'[s{i}]')
        for j,z in enumerate(t.get('sound_effects',[]),start=len(t['layers'])):
            seconds=float(z['seconds']);at=float(z['at'])
            args+=['-ss',str(float(z.get('start',0))),'-t',str(seconds),'-protocol_whitelist','file,pipe','-i',z['path']]
            fx.append(f"[{j}:a:0]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,aresample=44100,asetpts=PTS-STARTPTS,atrim=duration={seconds},volume={float(z.get('volume',85))/100:.3f},afade=t=in:d=0.04,afade=t=out:st={max(.01,seconds-.06):.3f}:d=0.05,adelay={round(at*1000)}:all=1,apad,atrim=duration={t['length']}[fx{j}]")
            voices.append(f'[fx{j}]')
        for idx,voice in enumerate(spoken,start=len(t['layers'])+len(t.get('sound_effects',[]))):
            args+=['-protocol_whitelist','file,pipe','-i',voice['file']]
            pitch=voice['pitch'];speed=voice['tempo']/pitch
            fx.append(f"[{idx}:a:0]aresample=44100,asetrate={round(44100*pitch)},aresample=44100,atempo={speed:.5f},aformat=sample_fmts=fltp:channel_layouts=stereo,volume=1.45,afade=t=in:d=0.012,afade=t=out:st={max(.02,voice['seconds']-.06):.3f}:d=0.05,adelay={round(voice['start']*1000)}:all=1,apad,atrim=duration={t['length']}[voice{idx}]")
            voices.append(f'[voice{idx}]')
        if scripted:
            # A single source traversal. Blend the last 8 frames into the preceding head handle.
            fx.extend([f'[{v}]fps=25,format=yuv420p,settb=1/25,split=2[tail][head]',
                       f'[tail]trim=start_frame=8,setpts=PTS-STARTPTS[body]',
                       f'[head]trim=end_frame=9,setpts=PTS-STARTPTS[incoming]',
                       f"[body][incoming]xfade=transition=fade:duration=0.32:offset={t['length']-.32:.3f}[seamed]"])
            v='seamed'
        shutil.copyfile(Path(os.environ['SystemRoot'])/'Fonts/simhei.ttf',folder/'font.ttf')
        if t['platform']=='dy':
            scene=t['copy']['title'];wrapped=scene[:16]+('\n'+scene[16:] if len(scene)>16 else '')
            (folder/'title.txt').write_text(wrapped,'utf8')
            title_size=max(17,min(34 if scripted else 26,int(462/max(8,min(16,len(scene))))))
            draw.append(f"drawtext=fontfile=font.ttf:textfile=title.txt:expansion=none:fontsize={title_size}:fontcolor=white:borderw=2:bordercolor=black:box=1:boxcolor=black@0.48:boxborderw=7:x=(w-tw)/2:y=30:line_spacing=5")
        if bgo30:
            title_size=min(38,444//max(1,len(scene)))
            draw[-1]=f"drawtext=fontfile=font.ttf:textfile=title.txt:expansion=none:fontsize={title_size}:fontcolor=white:borderw=1:bordercolor=white:box=1:boxcolor=0x141627@0.88:boxborderw=12:x=(w-tw)/2:y=114"
            if t['script']['count']==2:
                for j,actor in enumerate(t['script']['actors']):
                    (folder/f'role{j}.txt').write_text(actor,'utf8')
                    mid=(124,359)[j]
                    draw.append(f"drawtext=fontfile=font.ttf:textfile=role{j}.txt:expansion=none:fontsize=25:fontcolor=0x202330:box=1:boxcolor=0xFFE180:boxborderw=6:x={mid}-tw/2:y=253"+(f":enable='not(between(t,{solo[0]-.004:.3f},{solo[1]-.024:.3f}))'" if solo else ''))
        for j,x in enumerate(t['timeline']):
            if scripted:
                x=dict(x)
                if t['script']['speech']=='拟人' and (not bgo30 or t['script']['count']==2):x['text']=x['role']+'：'+x['text']
                if j==0:x['at']=.28;x['seconds']-=.28
                if len(x['text'])>14:x['text']=x['text'][:12]+'\n'+x['text'][12:]
            (folder/f'cap{j}.txt').write_text(x['text'],'utf8')
            color=['white','0xFFE47C'][j]
            if bgo30:
                cap_size=min(36,423//max(map(len,x['text'].splitlines())))
                draw.append(f"drawtext=fontfile=font.ttf:textfile=cap{j}.txt:expansion=none:fontsize={cap_size}:fontcolor={color}:borderw=2:bordercolor=black:box=1:boxcolor=0x111224@0.78:boxborderw=10:x=(w-tw)/2-18:y=708:enable='between(t,{x['at']},{x['at']+x['seconds']})'")
                continue
            draw.append(f"drawtext=fontfile=font.ttf:textfile=cap{j}.txt:expansion=none:fontsize={32 if scripted else 28}:fontcolor={color}:borderw=2:bordercolor=black:box=1:boxcolor=black@0.45:boxborderw=8:x=(w-tw)/2:y={824 if scripted else 842}:enable='between(t,{x['at']},{x['at']+x['seconds']})'")
        if t.get('fade'):draw+=['fade=t=in:st=0:d=0.2',f"fade=t=out:st={t['length']-.22}:d=0.21"]
        fx+=['['+v+']'+','.join(draw)+',format=yuv420p[video]']
        if voices:fx+=[''.join(voices)+f'amix=inputs={len(voices)}:duration=longest:normalize=0,alimiter=limit=0.8:level=disabled[sound]']
        else:fx+=[f"anullsrc=r=44100:cl=stereo,atrim=duration={t['length']}[sound]"]
        ff(args+['-filter_complex_threads',2,'-filter_complex',';'.join(fx),'-map','[video]','-map','[sound]','-t',t['length'],'-c:v','libx264','-pix_fmt','yuv420p','-crf',19,'-preset','veryfast','-threads',3,'-c:a','aac','-b:a','128k','-movflags','+faststart',output],folder,110)
        meta=probe(output)
        if (meta['w'],meta['h'])!=(540,960) or abs(meta['duration']-t['length'])>.16:fail('输出尺寸或时长异常')
        import studio_v9
        meta.update(tracks=len(voices),mean_db=studio_v9.level(output),green_crops=crops)
        if scripted:
            meta.update(voices=[{k:v for k,v in z.items() if k!='file'} for z in spoken],script=t['script'],
                        seam_seconds=.32,shots=t.get('shots',[]),balance=gain,source_audio_muted=True,independent_effects=len(t['sound_effects']),bgm=False)
        return output,meta
    except Exception:tidy(seq);raise
def verify_render(t,path):
    """Full-stream machine gate; warnings flow onward, hard faults trigger re-render."""
    hard=[];warnings=[];codes=[]
    if t.get('platform')=='xhs':
        try:
            with Image.open(path) as image:
                image.load();width,height=image.size
                spread=sum(ImageStat.Stat(image.convert('RGB').resize((48,84))).stddev)/3
            if width!=1080 or height<=0:hard.append('小红书成图画布尺寸异常');codes.append('PHOTO_SIZE')
            if spread<3:hard.append('小红书成图为空白或纯色');codes.append('PHOTO_BLANK')
        except Exception:
            hard.append('小红书成图无法完整解码');codes.append('PHOTO_DECODE')
        return {'decoded_frames':1,'expected_frames':1,'green_coverage':[],'hard_faults':hard,'warnings':warnings,
                'codes':sorted(set(codes)),'full_decode':not hard}
    length=float(t['length']);expected=max(1,round(length*25))
    run=subprocess.run([str(a.FF),'-nostdin','-hide_banner','-loglevel','error','-i',str(path),
                        '-vf','fps=25,scale=48:84','-f','rawvideo','-pix_fmt','rgb24','-'],
                       capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    size=48*84*3;data=run.stdout;count=len(data)//size
    if run.returncode or len(data)%size:
        hard.append('成片逐帧解码失败');codes.append('FRAME_DECODE')
    if count<expected-2:
        hard.append('成片有效帧数不足，可能提前结束');codes.append('FRAME_COUNT')
    luminance=[];changes=[];previous=None
    for offset in range(0,count*size,size):
        frame=data[offset:offset+size]
        values=frame[::97]
        luminance.append(sum(values)/max(1,len(values)))
        if previous is not None:
            changes.append(sum(abs(x-y) for x,y in zip(values,previous))/max(1,len(values)))
        previous=values
    if luminance and (luminance[0]<4 or luminance[-1]<4):
        hard.append('首帧或末帧为黑屏');codes.append('BLACK_ENDPOINT')
    if luminance and sum(x<4 for x in luminance)/len(luminance)>.08:
        hard.append('全片黑帧比例超过机器质量门上限');codes.append('BLACK_FRAMES')
    if changes and sum(x<.25 for x in changes)/len(changes)>.98:
        warnings.append('全片动态帧占比偏低，已标记供手机端终审')
    coverage=[]
    for layer in t.get('layers',[]):
        if layer.get('role')!='绿幕':continue
        at=float(layer.get('at',0));seconds=float(layer.get('seconds',0));source=float(layer.get('source_seconds',seconds))
        item={'label':layer.get('label',''),'from':at,'to':round(at+seconds,3),'source_seconds':source,
              'pad_mode':layer.get('pad_mode',''),'tail_freeze_seconds':0 if t.get('script') else round(green_padding(layer),3),
              'covers_last_frame':at+seconds>=length-.041}
        if not item['covers_last_frame']:
            hard.append(item['label']+'绿幕未覆盖到最后一帧');codes.append('GREEN_END_COVERAGE')
        if not t.get('script') and layer.get('label')=='我' and at>.041:
            hard.append('“我”绿幕没有从第一帧开始');codes.append('GREEN_FIRST_FRAME')
        coverage.append(item)
    seam={}
    if t.get('script') and count>=10:
        first=data[:size];last=data[(count-1)*size:count*size]
        gap=sum(abs(i-j) for i,j in zip(first,last))/size
        seam=dict(mean_abs_delta=round(gap,3),tail_motion=round(max(changes[-6:]),3),head_motion=round(max(changes[:6]),3))
        if gap>max(15,4*max(changes[:6]+changes[-6:])):hard.append('首尾色差异常');codes.append('SEAM_JUMP')
        if max(changes[-6:])<.08:hard.append('末帧持续冻结');codes.append('FROZEN_TAIL')
        from line_senses import pcm
        wave=pcm(path);edge=max(float(abs(wave[:640]).max()),float(abs(wave[-640:]).max()))
        seam['audio_edge_peak']=round(edge,5)
        if edge>.05:hard.append('声音在循环边界未收住');codes.append('AUDIO_EDGE')
    audio_report=audio.verify_mix(t,path)
    hard.extend(audio_report['hard_faults']);warnings.extend(audio_report['warnings']);codes.extend(audio_report['codes'])
    framing=[]
    if t.get('shots'):
        from line_framing import inspect
        framing=inspect(t)
        for item in framing:
            hard.extend(item['hard']);warnings.extend(item['warnings'])
            if item['hard']:codes.append('SUBJECT_FRAMING')
    source_report=green_source_report(t)
    for item in source_report:
        label=item['label'] or '未命名角色'
        if item['decoded']!=item['expected']:
            hard.append(label+'绿幕源帧无法完整解码');codes.append('GREEN_SOURCE_DECODE')
            continue
        if item['min_green_ratio']<.08:
            hard.append(label+'素材不是合格绿幕，底色或非绿背景占比异常');codes.append('GREEN_BACKGROUND')
        if item['min_subject_ratio']<.005:
            hard.append(label+'绿幕采样帧缺少可见主体');codes.append('GREEN_SUBJECT_MISSING')
    return {'decoded_frames':count,'expected_frames':expected,'first_luma':round(luminance[0],2) if luminance else None,
            'last_luma':round(luminance[-1],2) if luminance else None,'black_frames':sum(x<4 for x in luminance),
            'dynamic_frame_ratio':round(sum(x>=.25 for x in changes)/len(changes),4) if changes else 0,
            'seam':seam,'framing':framing,'green_coverage':coverage,'green_source':source_report,'audio_check':audio_report,'hard_faults':hard,'warnings':warnings,'codes':sorted(set(codes)),
            'full_decode':not run.returncode and count>=expected-2 and audio_report.get('metrics',{}).get('full_decode',False)}


def photo(t,seq,native=False):
    folder=b.OUT/'临时'/seq
    if not b.safe(folder):fail('临时目录异常')
    folder.mkdir(parents=True)
    try:
        output=folder/'out.jpg'
        shutil.copyfile(Path(os.environ['SystemRoot'])/'Fonts/simhei.ttf',folder/'font.ttf')
        # A fixed 1080 px canvas keeps marker size consistent across source images.
        filters=["scale=1080:-2"]
        for i,text in enumerate([] if native else t.get('tags',[])):
            x,y=t['coords'][i]
            (folder/f'tag{i}.txt').write_text(text,'utf8')
            # The coordinate is the label centre, matching the editor preview and click position.
            px=f"max(16\\,min(w-text_w-16\\,w*{x:.5f}-text_w/2))"
            py=f"max(16\\,min(h-text_h-16\\,h*{y:.5f}-text_h/2))"
            filters.append(f"drawtext=fontfile=font.ttf:textfile=tag{i}.txt:expansion=none:fontsize=46:fontcolor=white:borderw=2:bordercolor=black:box=1:boxcolor=black@0.68:boxborderw=9:x={px}:y={py}")
        a.ff(['-loglevel','error','-protocol_whitelist','file,pipe','-i',t['layers'][0]['path'],'-frames:v',1,'-vf',','.join(filters),'-q:v',2,output],folder,35)
        return output,dict(tracks=0,markers=0 if native else len(t.get('tags',[])),native_clean=native,rendered=True,canvas_width=1080,marker_font=46,alignment='center')
    except Exception:tidy(seq);raise

def tidy(seq):
    if not re.fullmatch('[0-9a-f]{32}',seq):return
    p=b.OUT/'临时'/seq
    if b.safe(p) and p.exists() and p.resolve().parent==b.OUT/'临时':
        for f in p.iterdir():
            if f.is_file() and re.fullmatch(r'(?:(?:actor|cap|tag)\d+\.txt|voice[01]\.wav|lines\.json|title\.txt|font\.ttf|out\.(?:mp4|jpg))',f.name):f.unlink(missing_ok=True)
        if not any(p.iterdir()):p.rmdir()
