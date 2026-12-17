"""Three deterministic passes: script, shot plan and checks. Never sends media."""
from pathlib import Path
import re,random,uuid,hashlib,os,shutil,json
import line_assets as b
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
mood={'跳舞':'欢快','等待':'紧张','寻找':'着急','探头':'好奇','松口气':'放松','鼓掌':'欣喜','看手机':'疑惑','惊讶':'意外','忙碌':'着急','张望':'好奇','点头':'认同'}
memes={'跳舞':'反差踩点','等待':'嘴硬等待','寻找':'转身忘物','探头':'好奇偷看','松口气':'收工反转','鼓掌':'捧场反差','看手机':'消息反转','惊讶':'突发反转','忙碌':'忙中出错','张望':'好奇回头','点头':'新人反差'}
def enrich(z):
    z.setdefault('meme',memes.get(z.get('action',''),'情景反差'))
    z.setdefault('reaction_type','宠物动态' if z.get('action') in ('跳舞','等待','看手机','松口气','点头') else '魔改搞笑')
    z.setdefault('pace','短停再接')
    return z

def external_scripts(board,plat):
    result=[]
    if not b.COPY.is_dir():return result
    for p in sorted(b.COPY.glob('*.txt')):
        is_ktv='KTV' in p.name.upper() or '商务' in p.name
        if (board=='商务KTV')!=is_ktv:continue
        for line in p.read_text('utf8').splitlines():
            cells=[x.strip() for x in line.split('|')]
            if len(cells)==4:one,two,emotion,act=cells;title=board+'｜'+two
            elif len(cells)==5:title,one,two,emotion,act=cells
            else:continue
            z=dict(title=title[:32],body=one+'，'+two+'。',parts=[one,two],mood=emotion,action=act,theme=p.stem,pace='短停再接',key='文件:'+p.name+':'+str(len(result)+1),source=str(p))
            result.append(enrich(z))
    return result

def scripts(board,plat,wb):
    result=external_scripts(board,plat)
    for i,line in enumerate(seeds.get(board,'').splitlines()):
        theme,one,*ends,act=line.split('|')
        assert len(ends)==10,(i,len(ends))
        for j,two in enumerate(ends):
            title=(theme if plat=='dy' else ('今日小记' if board=='BGO' else '包房手记'))+'｜'+two
            body=one+'，'+two+'。'+('虚构演绎，仅供娱乐。' if plat=='dy' else ('写下这个候场小片段。' if board=='BGO' else '记下一段包房日常。')+'情景演绎。')
            result.append(enrich(dict(title=title[:32],body=body,parts=[one,two],mood=mood[act],action=act,theme=theme,pace='前轻后重' if i%2 else '短停再接',key=f'{i+1}-{j+1}')))
    # Keep the reviewed, line-specific variants as selectable starting points.
    return result
def xhs_scripts():
    """Independent Xiaohongshu copy; never reads Douyin business scripts."""
    rows = [
        ('光线刚刚好', '窗边的光慢慢移过来', '把这一刻收进今天的图文里', '温和', '点头'),
        ('今日留白', '给忙碌留一点空白', '也让画面保留自然的呼吸感', '放松', '等待'),
        ('一页小记录', '翻到今天这一页', '记下一件平凡但值得保留的小事', '温和', '看手机'),
        ('风经过的时候', '窗帘轻轻动了一下', '画面里多了一点柔软的动态', '放松', '点头'),
        ('今日份好心情', '先整理好自己的节奏', '再把喜欢的画面分享出来', '欢快', '跳舞'),
        ('生活里的小发现', '换个角度重新看了一遍', '原来细节也可以这么有趣', '好奇', '寻找'),
        ('慢慢整理好', '把桌面和思绪一起收好', '最后留下一张干净的照片', '放松', '忙碌'),
        ('今天的纪念', '没有复杂的情节和承诺', '只记录一个轻松自然的瞬间', '温和', '鼓掌'),
    ]
    return [enrich(dict(title=title, body=one + '，' + two + '。', parts=[one, two],
                        mood=mood, action=action, pace='短停再接', meme='生活切片',
                        reaction_type='宠物动态', key='xhs-' + str(i + 1),
                        source='xhs_independent_builtin'))
            for i, (title, one, two, mood, action) in enumerate(rows)]


def timeline(t):
    z=t['copy'];sp=t.get('split',2.3);length=t.get('length',5.5)
    if not 4<=length<=7 or not .9<=sp<=length-.9:fail('片长应为 4 到 7 秒，分段点两侧至少留 0.9 秒')
    return [dict(at=0,seconds=round(sp-.18,2),pause=.18,mood='铺垫',text=z['parts'][0],emphasis=z['parts'][0][-4:],need=t['board']+'底图',position='下方',audio_need='底图原声静音'),dict(at=sp,seconds=round(length-sp,2),pause=0,mood=z['mood'],text=z['parts'][1],emphasis=z['parts'][1][-4:],need=z.get('reaction_type','宠物动态')+' '+z['action']+'反应',position='下方',audio_need=z['mood']+'情绪配音＋自动热门BGM',meme=z.get('meme','情景反差'))]
def checkcopy(z):
    enrich(z)
    if any(not isinstance(z.get(k),str) or not z[k].strip() or len(z[k])>n for k,n in dict(title=32,body=480,mood=12,action=14,pace=22,meme=20,reaction_type=12).items()):fail('标题、正文、梗类型、情绪、动作或节奏为空或过长')
    if z['reaction_type'] not in ('宠物动态','魔改搞笑'):fail('反应分支仅支持宠物动态或魔改搞笑')
    if len(z['parts'])!=2 or any(not isinstance(x,str) or not x.strip() or len(x)>16 or '\n' in x for x in z['parts']):fail('分镜需两段文字，每段 1 至 16 字')
    s=' '.join([z['title'],z['body'],*z['parts']])
    safe_text(s,{})
    if re.search(r'(?:稳赚|承诺收益|全网第一|必火|包过|百分百|绝对有效|[。？！、，]{3,}|加我|联系方式|评论.{0,4}联系)',s):fail('文案有敏感词、过度承诺或重复标点')
def labels(height='',alias='',hobby=''):
    if not re.fullmatch(r'1\d\d|2[0-2]\d',height) or not re.fullmatch('[\u3400-\u9fffA-Za-z]{1,8}',alias):fail('请核对三位身高与无标点艺名')
    if hobby and not re.fullmatch('[\u3400-\u9fffA-Za-z]{1,8}',hobby):fail('兴趣限中文或字母，不要标点')
    safe_text(alias+hobby,{})
    return ['身高 '+height+' '+alias]+([random.choice(['爱好 ','兴趣 '])+hobby] if hobby else [])
def end(t,z):return min(t['length'],round(z['at']+z['seconds'],3))
def render(t,seq):
    # Each input is read once. No stream_loop, no frozen reaction at the end.
    folder=b.OUT/'临时'/seq
    if not b.safe(folder):fail('临时目录异常')
    folder.mkdir(parents=True)
    try:
        output=folder/'out.mp4'
        args=['-loglevel','error'];fx=[];voices=[];v='main';draw=[]
        for i,z in enumerate(t['layers']):
            suffix=Path(z['path']).suffix.lower()
            if suffix in ('.png','.webp','.jpg','.jpeg'):args+=['-loop',1,'-framerate',25]
            elif not i and suffix=='.gif':args+=['-ignore_loop',0,'-stream_loop','-1']
            args+=['-ss',z['start'],'-t',z['seconds'],'-protocol_whitelist','file,pipe','-i',z['path']]
            at=z['at'];until=end(t,z);role=z['role']
            if not i:
                fx+=['[0:v]setpts=PTS-STARTPTS,fps=25,split=2[b][f]','[b]scale=540:960:force_original_aspect_ratio=increase,crop=540:960,gblur=sigma=18,eq=brightness=-0.25[bg]','[f]scale=540:960:force_original_aspect_ratio=decrease[fg]','[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1[main]']
            elif role not in ('音效','背景音乐','配音'):
                scale=z['width']
                key=',chromakey=0x00FF00:0.18:0.08' if z['green'] else ''
                x='22' if z['side']=='左' else 'W-w-22' if z['side']=='右' else '(W-w)/2'
                y=112 if role!='转场' else 425
                fx+=[f'[{i}:v]setpts=PTS-STARTPTS,fps=25,scale={scale}:230:force_original_aspect_ratio=decrease,format=yuva420p{key},setpts=PTS+{at}/TB[r{i}]',
                    f"[{v}][r{i}]overlay={x}:{y}:enable='between(t,{at},{until})':eof_action=pass:repeatlast=0[m{i}]"]
                v='m'+str(i)
                if z['label']:
                    (folder/f'actor{i}.txt').write_text(z['label'],'utf8')
                    pos='32' if z['side']=='左' else 'w-tw-32' if z['side']=='右' else '(w-tw)/2'
                    draw.append(f"drawtext=fontfile=font.ttf:textfile=actor{i}.txt:expansion=none:fontsize=24:fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=5:x={pos}:y=350:enable='between(t,{at},{until})'")
            if z['volume'] and z['audio']:
                fx.append(f"[{i}:a:0]aresample=44100,asetpts=PTS-STARTPTS,atrim=duration={z['seconds']},volume={z['volume']/100:.3f},afade=t=in:d=0.14,afade=t=out:st={max(.01,z['seconds']-.15):.3f}:d=.14,adelay={round(at*1000)}:all=1,apad,atrim=duration={t['length']}[s{i}]".replace('d=.14','d=0.14'))
                voices.append(f'[s{i}]')
        shutil.copyfile(Path(os.environ['SystemRoot'])/'Fonts/simhei.ttf',folder/'font.ttf')
        for j,x in enumerate(t['timeline']):
            (folder/f'cap{j}.txt').write_text(x['text'],'utf8')
            color=['white','0xFFE47C'][j]
            draw.append(f"drawtext=fontfile=font.ttf:textfile=cap{j}.txt:expansion=none:fontsize=29:fontcolor={color}:borderw=2:bordercolor=black:box=1:boxcolor=black@0.45:boxborderw=8:x=(w-tw)/2:y=688:enable='between(t,{x['at']},{x['at']+x['seconds']})'")
        if t.get('fade'):draw+=['fade=t=in:st=0:d=0.2',f"fade=t=out:st={t['length']-.22}:d=0.21"]
        fx+=['['+v+']'+','.join(draw)+',format=yuv420p[video]']
        if voices:fx+=[''.join(voices)+f'amix=inputs={len(voices)}:duration=longest:normalize=0,alimiter=limit=0.9[sound]']
        else:fx+=[f"anullsrc=r=44100:cl=stereo,atrim=duration={t['length']}[sound]"]
        ff(args+['-filter_complex_threads',2,'-filter_complex',';'.join(fx),'-map','[video]','-map','[sound]','-t',t['length'],'-c:v','libx264','-crf',19,'-preset','veryfast','-threads',3,'-c:a','aac','-b:a','128k','-movflags','+faststart',output],folder,110)
        meta=probe(output)
        if (meta['w'],meta['h'])!=(540,960) or abs(meta['duration']-t['length'])>.16:fail('输出尺寸或时长异常')
        import studio_v9
        meta.update(tracks=len(voices),mean_db=studio_v9.level(output))
        return output,meta
    except Exception:tidy(seq);raise
def photo(t,seq):
    folder=b.OUT/'临时'/seq
    if not b.safe(folder):fail('临时目录异常')
    folder.mkdir(parents=True)
    try:
        output=folder/'out.jpg'
        shutil.copyfile(Path(os.environ['SystemRoot'])/'Fonts/simhei.ttf',folder/'font.ttf')
        # A fixed 1080 px canvas keeps marker size consistent across source images.
        filters=["scale=1080:-2"]
        for i,text in enumerate(t.get('tags',[])):
            x,y=t['coords'][i]
            (folder/f'tag{i}.txt').write_text(text,'utf8')
            # The coordinate is the label centre, matching the editor preview and click position.
            px=f"max(16\\,min(w-text_w-16\\,w*{x:.5f}-text_w/2))"
            py=f"max(16\\,min(h-text_h-16\\,h*{y:.5f}-text_h/2))"
            filters.append(f"drawtext=fontfile=font.ttf:textfile=tag{i}.txt:expansion=none:fontsize=46:fontcolor=white:borderw=2:bordercolor=black:box=1:boxcolor=black@0.68:boxborderw=9:x={px}:y={py}")
        a.ff(['-loglevel','error','-protocol_whitelist','file,pipe','-i',t['layers'][0]['path'],'-frames:v',1,'-vf',','.join(filters),'-q:v',2,output],folder,35)
        return output,dict(tracks=0,markers=len(t.get('tags',[])),rendered=True,canvas_width=1080,marker_font=46,alignment='center')
    except Exception:tidy(seq);raise

def tidy(seq):
    if not re.fullmatch('[0-9a-f]{32}',seq):return
    p=b.OUT/'临时'/seq
    if b.safe(p) and p.exists() and p.resolve().parent==b.OUT/'临时':
        for f in p.iterdir():
            if f.is_file() and re.fullmatch(r'(?:(?:actor|cap|tag)\d+\.txt|font\.ttf|out\.(?:mp4|jpg))',f.name):f.unlink(missing_ok=True)
        if not any(p.iterdir()):p.rmdir()
