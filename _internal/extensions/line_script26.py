"""F26 · canonical direction shared by the writer, timeline, selector and mixer."""
import math,re,hashlib,json,subprocess,wave,os,array,tempfile
from pathlib import Path
import line_assets as b
from story_api import fail
FORMS=('双人情感剧','双人冲突反差','单绿幕动态','旁白动态')
E=b.EMOTIONS
# Original local fallback when model credentials/network are unavailable.
SEEDS={
 'BGO':[
 (2,'排练结束后我的腿','脑子已经会了','腿还在加载',2,0,'舞者','反应'),
 (1,'领舞说今天只练一遍','最后一遍了','第几次最后',3,2,'领舞/队员','拟人'),
 (0,'第一次上台前手在抖','我怕踩错拍','踩我的影子',1,0,'新人/搭档','拟人'),
 (3,'收工后最安静的十分钟','灯一盏盏熄了','脑子还在数拍子',2,0,'舞者','旁白'),
 (2,'前奏一响我就知道','脚步记住了','方向记反了',0,2,'队员','拟人'),
 (1,'舞台上最默契的搭档','你先转身','咱俩转反了',3,0,'队员/搭档','拟人'),
 (0,'彩排时搭档悄悄挪了一步','你站灯下吧','一起才好看',1,0,'队友/搭档','拟人'),
 (3,'数拍数到下班以后','电梯响了一声','我顺手接了个八拍',3,0,'队员','旁白')],
 '商务KTV':[
 (1,'包厢里那支没人点的歌','谁点的高音','你刚才点的',2,0,'领班/同事','拟人'),
 (2,'话筒刚传到我手上','前奏很熟悉','歌词不认识',2,0,'我','反应'),
 (3,'收好最后一支话筒','忙了一整晚','最想听的是安静',0,1,'值班员','旁白'),
 (0,'同事记住了我忘记的事','我嗓子哑了','温水在你左边',1,0,'同事/搭档','拟人'),
 (1,'说好交班前最后一首','还能唱一首','你先看表',3,2,'同事/领班','拟人'),
 (2,'包厢点歌屏切到原唱','刚觉得自己行了','原唱被关了',2,0,'我','拟人'),
 (3,'离开包厢才发现','手里一直握着的','是遥控器不是话筒',0,2,'同事','旁白'),
 (0,'同事帮我解围的那个瞬间','忘了下一句','我来接和声',1,0,'我/同事','拟人')]}
def short(x,n=20):
    if not isinstance(x,str) or not re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9、 ，。！？·/＋+—-]{1,'+str(n)+'}',x.strip()):return ''
    if re.search('加我|联系方式|保证收益|包过|[0-9]{6,}|微信|扫码',x):return ''
    return x.strip()
def direct(z,proposal=None):
    p=proposal if isinstance(proposal,dict) else {}
    kind=p.get('form')
    cast=p.get('actors')
    cast=[short(v,7) for v in cast] if isinstance(cast,list) and len(cast)<=2 else []
    valid=kind in FORMS and all(cast) and not p.get('uncertain')
    if valid and kind in FORMS[:2]:
        valid=(len(set(cast))==2 and z.get('dialogue')=='双人补刀' and bool(short(p.get('relation'))) and
               bool(short(p.get('reason'),64)) and z['parts'][0]!=z['parts'][1] and p.get('interaction') is True)
    elif valid:valid=len(cast)==1 and not p.get('interaction') and z.get('dialogue')!='双人补刀'
    if not valid:
        kind=FORMS[2];cast=['我']
    dual=kind in FORMS[:2]
    z['dialogue']='双人补刀' if dual else '单人兼容'
    if not dual:
        z['partner_action']='';z['partner_mood']=''
        if not valid:z['body']='，'.join(z['parts'])+'。'
    elif z.get('partner_action') not in E:fail('第二个角色缺少情绪')
    def pair(k,d):
        vals=p.get(k)
        return [short(v) for v in vals] if isinstance(vals,list) and len(vals)==2 and all(short(v) for v in vals) else d
    speech=p.get('speech') if valid else '反应'
    if kind==FORMS[3]:speech='旁白'
    elif speech not in ('拟人','反应'):speech='拟人' if dual else '反应'
    texts=z['parts']
    # Work in whole frames. Leave silence for an overlap-free cut and an audible punchline.
    spoken=speech!='反应'
    spans=[max(1.54 if not spoken else 1.88,(.78+len(v)*.30 if spoken else .75+len(v)*.19)) for v in texts]
    spans[0]+=.22;spans[1]+=.36
    length=sum(spans)
    hint=p.get('seconds')
    if valid and isinstance(hint,(int,float)) and math.isfinite(hint) and length<hint<length+1.1:length=hint
    sec=math.ceil(max(3.84,length)*25-1e-6)/25
    at=round(spans[0]*25)/25
    late=dual and p.get('entry')=='反转登场' and any(x in z['title']+z['body'] for x in ['突然出现','吓一跳','反转登场','突然冒出'])
    cue=p.get('cue')
    cue=cue if cue in ['开场','接话','收尾'] else '接话'
    beat={'开场':.35,'接话':at+.06,'收尾':sec-1.36}[cue]
    if late:beat=max(at,beat)
    reason=short(p.get('reason'),64) if valid else '缺少明确互动依据，按单角色反应处理'
    z['direction']=dict(form=kind,actors=cast,count=len(cast),reason=reason or '按独立叙述与动作判断',
        relation=(short(p.get('relation')) or '搭档') if dual else '独立视角',style=short(p.get('style')) or ('搭档接话' if dual else '动作反应'),
        expressions=pair('expressions',[z['mood'],z.get('partner_mood') or '停顿']),actions=pair('actions',['看向镜头','回应梗点']),
        entry='反转登场' if late else '同时同框' if dual else '单人开场',speech=speech,
        lines=texts,seconds=sec,split=at,cue=cue,cue_at=round(beat,3),uncertain=not valid or bool(p.get('uncertain')),interaction=dual)
    return z
def candidates(board):
    from line_maker import enrich,EMOTION_MOOD
    pool=[]
    for i,(kind,title,one,two,left,right,names,speech) in enumerate(SEEDS[board]):
        cast=names.split('/');dual=kind<2
        z=enrich(dict(title=title,parts=[one,two],body=one+'，'+two+'。',mood=EMOTION_MOOD[E[left]],action=E[left],
            partner_action=E[right] if dual else '',partner_mood=EMOTION_MOOD[E[right]] if dual else '',
            dialogue='双人补刀' if dual else '单人兼容',source='F26-local',key='F26-'+board+str(i)))
        pool.append(direct(z,dict(form=FORMS[kind],actors=cast,relation='工作搭档',style=['互相照应','搭档反差','动作吐槽','生活旁白'][kind],
            reason=['对话从紧张到被接住','后一句反转前一句的预期','一个人便能完成动作和梗点','完整叙述，角色只做辅助动作'][kind],
            interaction=dual,actions=[['侧身等待','靠近回应'],['抛出话头','反向接话'],['动作铺垫','表情反转'],['画面铺垫','收束停顿']][kind],
            speech=speech,cue='收尾' if speech=='旁白' else '接话')))
    return pool
def plan(t):
    p=t['copy']['direction']
    t['script']=p;t['length']=p['seconds'];t['split']=p['split'];t['fade']=False
    t['timeline']=timeline(t)
# F32: measured speech sets the cut. The approved words, roles and direction stay untouched.
TIMING=('seconds','split','cue_at','voice','cut')
RETURN=.90 # Seconds back on the opening framing, long enough for the loop blend.
LONGEST=15.6
def untimed(p):return {k:v for k,v in p.items() if k not in TIMING}
def cuttable(z):
    """Cut to the second role only when that role also owns the line and the sound."""
    p=z['direction']
    return p['count']==2 and p['entry']=='同时同框' and not p['uncertain'] and z.get('story30',{}).get('fx_actor',1)==1
def retime(p,voice,cut=False):
    """Pure function: the same direction and voice lengths always give the same timing."""
    if not voice:
        if not cut:return p
        seconds=math.ceil(max(p['seconds'],p['split']+.95+RETURN)*25-1e-6)/25
        return {**p,'seconds':seconds,'cut':True,'cue_at':round(seconds-1.36,3) if p['cue']=='收尾' else p['cue_at']}
    read=[.75+len(v)*.19 for v in p['lines']]
    gap=.28 if p['count']==2 else .36
    split=math.ceil(max(read[0],.30+voice[0]+gap-.10)*25-1e-6)/25
    seconds=math.ceil(max(3.84,split+read[1]+.36,split+.10+voice[1]+(.12+RETURN if cut else .50))*25-1e-6)/25
    if seconds>LONGEST:fail('配音实测共需 '+str(seconds)+' 秒，超过单条上限，请缩短台词')
    late=p['entry']=='反转登场'
    beat={'开场':.35,'接话':split+.06,'收尾':seconds-1.36}[p['cue']]
    return {**p,'seconds':seconds,'split':split,'cue_at':round(max(split,beat) if late else beat,3),'voice':voice,**({'cut':True} if cut else {})}
def measure(t):
    """Speak once before material matching. Silent scripts never start the speech engine."""
    p=t['copy']['direction'];cut=cuttable(t['copy']);spoken=None
    if p['speech']!='反应':
        with tempfile.TemporaryDirectory(prefix='hid-voice-') as box:
            folder=Path(box);speak([dict(text=v,male=bool(i and p['count']==2)) for i,v in enumerate(p['lines'])],folder)
            spoken=[round(tighten(folder/f'voice{i}.wav'),3) for i in range(len(p['lines']))]
    p=retime(p,spoken,cut)
    t['script']=p;t['length']=p['seconds'];t['split']=p['split'];t['timeline']=timeline(t);t['shots']=shots(t)
def shots(t):
    """Editorial cuts over the same two source clips. Nothing here restarts or loops a clip."""
    p=t['script'];names=p['actors'];talk=p['speech']!='反应'
    def shot(at,end,cast,view,lead,speaker):
        return dict(at=at,seconds=round(end-at,3),cast=cast,view=view,lead=lead,speaker=speaker if talk else '',
            fx=p['cue_at'] if at<=p['cue_at']<end else None)
    if not p.get('cut'):return [shot(0,p['seconds'],names,'同框' if p['count']==2 else '单人',names[-1],names[0] if p['count']==1 else '、'.join(names))]
    back=round(p['seconds']-RETURN,3)
    return [shot(0,p['split'],names,'同框',names[0],names[0]),shot(p['split'],back,names[1:],'单人近景',names[1],names[1]),
            shot(back,p['seconds'],names,'同框',names[0],'')]
def closeup(t):
    row=next((x for x in t.get('shots') or [] if x['view']=='单人近景'),None)
    return (row['at'],round(row['at']+row['seconds'],3)) if row else None
def tighten(file):
    """Drop the engine's own lead-in and tail silence, keep 30 ms either side, return seconds."""
    with wave.open(str(file)) as w:
        shape=w.getparams();raw=w.readframes(w.getnframes())
    if shape.sampwidth!=2 or not raw:fail('配音文件格式异常')
    data=array.array('h',raw);block=max(1,shape.framerate//100)*shape.nchannels
    loud=[max(map(abs,data[i:i+block])) for i in range(0,len(data),block)]
    peak=max(loud)
    if peak<200:fail('配音近乎静音，请检查系统语音包')
    live=[i for i,v in enumerate(loud) if v>max(60,peak*.02)]
    cut=data[max(0,live[0]-3)*block:(live[-1]+4)*block]
    with wave.open(str(file),'wb') as w:
        w.setparams(shape._replace(nframes=0));w.writeframes(cut.tobytes())
    return len(cut)/shape.nchannels/shape.framerate
def timeline(t):
    p=t['script'];z=t['copy'];result=[]
    for i,text in enumerate(p['lines']):
        at=p['split'] if i else 0
        end=p['seconds']-.32 if i else p['split']-.18
        role=p['actors'][min(i,len(p['actors'])-1)]
        result.append(dict(role=role,at=at,seconds=round(end-at,3),pause=.32 if i else .18,
            text=text,emphasis=text[-4:],mood=p['expressions'][i],action=p['actions'][i],
            need=p['entry']+' · '+p['actions'][i],position='中央' if p['count']==1 else ['左','右'][i],
            audio_need=p['speech'],speak_at=round(at+(.10 if i else .30),3)))
    return result
def specs(t):
    p=t['script'];z=t['copy']
    for i,label in enumerate(p['actors']):
        at=p['split'] if i and p['entry']=='反转登场' else 0
        yield label,z['partner_action' if i else 'action'],at,round(t['length']-at,3),('中央' if p['count']==1 else ['左','右'][i]),None
def sound(c,t,layers):
    import line_audio as audio
    t['sound_effects']=[]
    p=t['script'];idx=t['copy'].get('story30',{}).get('fx_actor',p['count']-1)
    tag=p['actors'][idx]
    emo=t['copy']['partner_action'] if idx==1 else t['copy']['action']
    cues=audio.approved(c,emo,t.get('auto',{}).get('excluded',[]))
    fits=[z for z in cues if .15<=float(z['trim_seconds'])<=t['length']-p['cue_at']-.31 and z['rights']=='已核对' and z.get('usage')=='抖音' and z.get('proof')]
    if not fits:fail('缺少符合情绪、授权和卡点时间的音效，原声保持静音')
    fx=audio.choose(c,fits,'f26:'+emo)
    t['sound_effects']=[dict(id='fx-'+fx['sha'][:16],sha=fx['sha'],path=fx['path'],name=fx['name'],role='独立音效',label=tag,
        at=p['cue_at'],seconds=round(fx['trim_seconds'],3),start=fx['trim_start'],volume=22 if p['speech']!='反应' else 76,emotion=emo,
        sound_type=fx['sound_type'],confidence=fx['confidence'],rights=fx['rights'],ai_mode=fx['ai_mode'])]
    t['match_notes'].append('底图和绿幕全部静音。主体音效 '+fx['name']+' 于 '+str(p['cue_at'])+' 秒进入，配音方式为'+p['speech'])
def check(t):
    p=t['script']
    base=t['copy']['direction']
    if p!=retime(base,p.get('voice'),bool(p.get('cut'))) or p['lines']!=t['copy']['parts'] or t['length']!=p['seconds'] or t['split']!=p['split']:fail('剧本、口播或时间轴已变化')
    if 'shots' in t and t['shots']!=shots(t) or p.get('cut') and not cuttable(t['copy']):fail('镜头安排与剧本不一致')
    expected=list(specs(t))
    if len(expected)!=len(t['layers'])-1 or len(expected)!=p['count']:fail('角色数量与剧本不一致')
    for layer,(name,emo,at,length,side,_) in zip(t['layers'][1:],expected):
        if (layer['label'],layer['scope'],layer['at'],layer['seconds'],layer['side'])!=(name,emo,at,length,side) or layer['volume']!=0:fail('角色、入场时间、位置或静音规则冲突')
    fx=t.get('sound_effects') or []
    if len(fx)!=1 or fx[0]['at']!=p['cue_at'] or fx[0]['label']!=p['actors'][t['copy'].get('story30',{}).get('fx_actor',-1)]:fail('每稿只允许一个已匹配的主体音效')
    if t['layers'][0]['volume'] or t.get('fade'):fail('底图必须静音，首尾禁止淡黑')
    if t['timeline'] and [(x['role'],x['at'],x['text']) for x in t['timeline']]!=[(x['role'],x['at'],x['text']) for x in timeline(t)]:fail('分镜台词与角色冲突')
def synthesize(t,folder):
    if t['script']['speech']=='反应':return []
    speak([dict(text=i['text'],male=bool(j and t['script']['count']==2)) for j,i in enumerate(t['timeline'])],folder)
    measured=t['script'].get('voice');voices=[]
    for i,shot in enumerate(t['timeline']):
        file=folder/f'voice{i}.wav'
        if measured:
            duration=tighten(file)
            if abs(duration-measured[i])>.08:fail('配音时长与分镜实测不一致，请重做分镜')
        else:
            with wave.open(str(file)) as w:duration=w.getnframes()/w.getframerate()
        target=shot['at']+shot['seconds']-shot['speak_at']-.06
        tempo=1. if measured else max(1.,duration/target)
        if measured and duration>target+.08:fail('配音超出本镜头时间')
        if tempo>1.65 or duration<.12:fail('配音时长无法在合理语速内匹配台词')
        pitch=([1.15,1.085][i] if t['script']['speech']=='拟人' else 1)
        voices.append(dict(file=file,start=shot['speak_at'],pitch=pitch,tempo=tempo,seconds=duration/tempo,role=shot['role']))
    if any(a['start']+a['seconds']>b['start'] for a,b in zip(voices,voices[1:])):fail('两句配音重叠')
    return voices


def speak(request,folder):
    """Windows speech engine only. Writes voice0.wav, voice1.wav in folder."""
    (folder/'lines.json').write_text(json.dumps(request,ensure_ascii=False),'utf-8-sig')
    command=r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$rows=Get-Content -Raw -Encoding UTF8 -LiteralPath '.\lines.json' | ConvertFrom-Json
$k=0
foreach($row in $rows){
    $voice=New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $available=@($voice.GetInstalledVoices() | Where-Object {$_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'zh-CN'})
        if ($available.Count -eq 0){throw 'No Chinese TTS installed'}
        $name=$available[0].VoiceInfo.Name
        if($row.male){foreach($v in $available){if($v.VoiceInfo.Gender -eq 'Male'){$name=$v.VoiceInfo.Name}}}
        $voice.SelectVoice($name)
        $voice.SetOutputToWaveFile((Join-Path (Get-Location).Path ("voice"+$k+".wav")))
        $voice.Speak([string]$row.text)
    }finally{$voice.Dispose()}
    $k++
}
"""
    exe=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    r=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',command],cwd=folder,timeout=25,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode:fail('本机中文配音失败，请检查系统语音包')


def balance(t,voices):
    # Compare active RMS of the selected cut to the quieter spoken line, before mixing.
    if not voices:return {}
    from line_senses import pcm
    def level(data):
        if len(data)<64:fail('音频太短，无法测量电平')
        rms=float((data**2).mean())**.5
        if rms<.0003:fail('配音或音效近乎静音')
        return rms
    ref=min(level(pcm(s['file'])) for s in voices)*1.45
    cut=t['sound_effects'][0]
    # Limit decode to the selected portion even for long source files.
    import array
    from story_api import FF
    r=subprocess.run([str(FF),'-v','error','-nostdin','-ss',str(cut['start']),'-t',str(cut['seconds']),'-protocol_whitelist','file,pipe','-i',cut['path'],'-vn','-ac','1','-ar','16000','-f','s16le','-'],capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW,timeout=12)
    if r.returncode or not r.stdout:fail('无法测量所选音效')
    samples=array.array('h',r.stdout)
    fx=(sum(i*i for i in samples)/len(samples))**.5/32768
    if fx<.0003:fail('音效片段近乎静音')
    cut['volume']=min(22.,math.floor(10000*ref*.32/fx)/100)
    return dict(voice_rms=round(ref,5),effect_rms=round(fx*cut['volume']/100,5),gain_pct=cut['volume'])


def foreground(v):
    return not re.search('两只|三只|双猫|双狗|和.*[猫狗]|猫狗共舞|羊与|猫.*看.*猫|狗.*嘲笑.*猫|采访|主持人|字幕|拼接|合集|手榴弹|炸弹|枪击|持枪|血腥|警铃',v['name'])
def anchor_ok(title):
    from frame_checks import norm
    key=norm(title)
    return 6<=len(key)<=48 and len(set(key))>=4
