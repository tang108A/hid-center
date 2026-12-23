"""Supervised F27 test-card console. Always entered by an authenticated local administrator.
No work starts on page load. Every action is scoped to this device, session and frozen card.
"""
import base64,hashlib,json,sqlite3,threading,time,uuid
from contextlib import closing
from pathlib import Path
from fastapi import Request,HTTPException
from story_api import fail,HOME
import ops_api, xhs_executor, frame_checks as fc
DATA=HOME/'data'
LOCK=threading.RLock()
active={}
def cards():
    path=DATA/'acceptance/F27/cards.json'
    if not path.exists():fail('本机尚未配置验收稿件')
    return json.loads(path.read_text('utf8'))
def ro(name):
    return sqlite3.connect((DATA/name).as_uri()+'?mode=ro',uri=True,timeout=4)
def health():
    import line_preflight
    return line_preflight.device_status()
def idle():
    s=health()
    if not (s['phone'] and s['board'] and s.get('enabled') and s.get('input')=='hid' and (s['platform'],s['ops']) in [('paused','manual'),('paused','auto'),('wechat','auto')] and not s.get('busy') and not s.get('unknown')):
        fail('启动前需平台暂停或空闲微信、1 号机与板子空闲在线')
    for name,queries in [
        ('app.db',["select 1 from assignments where status in ('pending','scheduled','held','running')","select 1 from commands where status in ('queued','delivered')","select 1 from hid_u2_verify where state='watching'"]),
        ('publish_ext.db',["select 1 from publish_jobs where state in ('queued','submitted','running','pending','preparing','ready_to_publish','publishing','verifying')"]),
        ('content_auto_ext.db',["select 1 from content_runs where state in ('queued','submitted','running','claimed')","select 1 from content_schedules where enabled=1"]),
        ('wechat_addons.db',["select 1 from group_tasks where status in ('scheduled','pending','running')"]),
        ('production_ext.db',["select 1 from production_jobs where status in ('queued','pending','running')"])]:
        with closing(ro(name)) as cx:
            for sql in queries:
                if cx.execute(sql).fetchone():fail('有其他任务待执行，保持暂停')
            if name=='app.db' and not cx.execute("select 1 from settings where key='recruiting' and json_extract(value,'$.enabled')=0").fetchone():fail('自动接待未关闭')
    return s
def audit(action,detail):
    p=DATA/'acceptance/F27/events.jsonl'
    p.parent.mkdir(exist_ok=True,parents=True)
    with p.open('a',encoding='utf8') as f:
        f.write(json.dumps(dict(time=time.strftime('%Y-%m-%d %H:%M:%S'),platform=active.get('platform',''),step=action,note=detail[:300]),ensure_ascii=False)+'\n')
def results():
    import line_delivery26 as checks
    data={}
    with closing(ro('content_auto_ext.db')) as c,closing(ro('publish_ext.db')) as db:
        c.row_factory=db.row_factory=sqlite3.Row
        for plat,d in cards().items():
            row=c.execute("select r.* from content_runs r join package_versions v using(version_id) where v.package_id=? and r.mode='live' and prepare_only=0 order by r.rowid desc limit 1",(d['package_id'],)).fetchone()
            if not row:continue
            item=data[plat]=dict(state=row['state'])
            if row['state']=='verified':
                j=db.execute("select * from publish_jobs where job_id=?",(row['job_id'],)).fetchone()
                if j and checks.receipt(row,j,DATA):item.update(rid=j['verification_id'],actual='private')
                else:item.update(state='review')
            else:
                follow=checks.supplementary(row,DATA)
                if follow:item.update(check='verified',actual='private',rid=follow['verification_id'],previous=follow['previous'])
    return data
def status():
    return dict(held=HOLD.exists(),results=results(),reading=bool(active.get("reading")),platform=active.get('platform',''),author=active.get('author',''),note=active.get('note',''),ready=active.get('ready',False),
                device=health(),files={k:dict(title=v['title'],body=v['body']+' '+' '.join('#'+i for i in v.get('hashtags',[])),tags=[z['text'] for z in v['image_tags']]) for k,v in cards().items()},
                remaining=max(0,int(active.get('end',0)-time.monotonic())),run=active.get('run',''))
def stop():
    if not active:return '当前没有验收会话'
    errors=[]
    runner=active['runner']
    for path,method,payload in [('/api/admin/platform-gate','PUT',dict(active_platform='paused',strict_mutex=True)),
        (runner.prefix+'view-stop','POST',{}),
        *(([(runner.prefix+'resume','POST',{})]) if active['initial']=='auto' else [])]:
        try:
            if path.endswith('/resume') and health()['platform']!='paused':raise RuntimeError('平台未暂停，保持接管')
            if path.endswith('/resume') and ops_api.is_manual():continue
            runner.session.call(path,method,payload)
        except Exception as ex:errors.append(str(ex)[:100])
    if active['prior_ops']=='manual':
        with ops_api.STATE_LOCK:
            ops_api.write_state('manual','partial' if errors else 'ok','验收收尾 '+('，'.join(errors) or '已恢复暂停，未开启微信接待'))
            ops_api.event('finish_qa27','auto','manual','验收结束，恢复原有人工锁')
    elif not errors and active['prior_gate']=='wechat' and not ops_api.is_manual():
        try:
            for _ in range(35):
                if not health().get('busy'):break
                time.sleep(1)
            idle()
            runner.session.call('/api/admin/platform-gate','PUT',dict(active_platform='wechat',strict_mutex=True))
        except Exception as ex:errors.append(str(ex)[:120])
    msg='验收结束，当前总闸 '+str(health()['platform'])+('，请检查 '+str(errors) if errors else '')
    audit('退出',msg)
    active.clear()
    return msg
def watch(key):
    while True:
        time.sleep(3)
        with LOCK:
            if active.get('key')!=key:return
            if active.get('reading'):
                with closing(ro('app.db')) as cx:
                    rec=cx.execute('select state,actual from hid_u2_verify where id=?',(active['reading'],)).fetchone()
                if rec and rec[0]!='watching':
                    audit('独立回读',str(rec));stop();return
            if active.get('run'):
                import content_auto_api as ca
                with closing(ca.db()) as c:
                    row=c.execute("select state,error from content_runs where run_id=?",(active['run'],)).fetchone()
                    if row and row[0] not in ('queued','submitted','running','claimed'):
                        audit('回执',row[0]+' '+(row[1] or ''));stop();return
            if time.monotonic()>active['end']:stop();return
HOLD=DATA/'acceptance/F27/hold.json'
def hold():
    r=active['runner']
    if not r.profile_ok or not active.get('attempted') or active.get('run'):fail('无法挂起')
    r.guard()
    with closing(ro('app.db')) as c:seq=c.execute('select max(id) from commands where device_id=1').fetchone()[0]
    checkpoint=dict(version=active['version'],platform=r.platform,author=r.author,binding=list(r.binding),profile=r.profile_ok,marks=getattr(r,'evidence',[]),pending=getattr(r,'pending_mark',None),seq=seq,initial=active['initial'],prior_ops=active['prior_ops'],prior_gate=active['prior_gate'],time=time.time())
    r.session.call('/api/admin/platform-gate','PUT',dict(active_platform='paused',strict_mutex=True))
    HOLD.write_text(json.dumps(checkpoint,ensure_ascii=False),'utf8')
    audit('挂起','保持人工接管，平台暂停，15 分钟内可恢复编辑')
    active.clear()
    return '已挂起编辑，平台暂停，请恢复或结束接管'
def start(plat,request,rejoin=False):
    import content_auto_api as ca,content_pack_api as cp
    if active or plat not in ('douyin','xhs'):fail('请先结束上一场验收')
    d=cards()[plat]
    if plat=='xhs':
        import line_xhs27 as note
        if not note.valid([v['text'] for v in d['image_tags']]) or d['hashtags']!=note.TOPICS or not note.acceptable(d['body']):fail('小红书验收稿不符合要求')
        with closing(ro('line17/desk.db')) as c:
            if not c.execute("select 1 from assets where json_extract(info,'$.sha')=? and json_extract(info,'$.rights')='已核对' and json_extract(info,'$.scope')='BGO/小红书' and coalesce(json_extract(info,'$.quality'),'') not in ('blocked','review')",(d['media_sha256'],)).fetchone():fail('图片授权或质量状态有变')
    with closing(ro('content_auto_ext.db')) as c:
        if c.execute("select 1 from content_runs r join package_versions v on v.version_id=r.version_id where v.package_id=? and r.mode='live' and prepare_only=0",(d['package_id'],)).fetchone():fail('本稿已有提交记录，禁止重复，请查历史回执')
    before=idle()
    saved=None
    if rejoin:
        saved=json.loads(HOLD.read_text('utf8'))
        with closing(ro('app.db')) as c:seq=c.execute('select max(id) from commands where device_id=1').fetchone()[0]
        if not 0<=time.time()-saved['time']<=900 or before['control']!='manual' or seq!=saved['seq'] or plat!=saved['platform']:fail('现场已变动，不能恢复')
    elif HOLD.exists():
        if time.time()-HOLD.stat().st_mtime>900:HOLD.rename(HOLD.with_name('expired-'+uuid.uuid4().hex+'.json'))
        else:fail('有挂起现场，请先恢复或结束接管')
    with closing(ro('app.db')) as cx:
        f=cx.execute('select path from materials where id=?',(d['material_ids'][0],)).fetchone()
        if not f or hashlib.sha256(Path(f[0]).read_bytes()).hexdigest()!=d['media_sha256']:fail('指定验收稿已变化')
    row=dict(cp.get_row(d['package_id']))
    if any(row[v]!=d[v] for v in ['platform','title','body','topic']) or json.loads(row['material_ids_json'])!=d['material_ids'] or json.loads(row['image_tags_json'])!=d['image_tags'] or row['comment'] or json.loads(row['hashtags_json'])!=d.get('hashtags',[]):fail('测试稿发生变化，请重新核对')
    if not row['confirmed']:cp.save_package(d['package_id'],cp.PackageIn(**d,confirmed=True))
    ver=ca.confirm_version(ca.ConfirmIn(package_id=d['package_id']),request)['version']
    snap=ver['snapshot']
    for k in ('platform','title','body','image_tags','media_sha256','material_ids'):
        if snap[k]!=d[k]:fail('确认版本与指定验收稿不一致')
    if snap.get('hashtags',[])!=d.get('hashtags',[]):fail('话题发生变化')
    snap['prepare_only']=True
    ss=xhs_executor.BrowserSession(ops_api.MAIN);ss.authorize(request)
    key=uuid.uuid4().hex
    runner=xhs_executor.XhsExecutor(dict(device_id=1,platform=plat,mode='live',job_id=key,author='',visibility='private',snapshot_json=json.dumps(snap)),ss,DATA/'app.db',DATA)
    runner.expected_number=d.get('number','')
    if saved and saved['version']!=ver['version_id']:
        # A caption revision before entering the text editor must not change the photo, title or tags.
        old=ca.public_version(ca.get_version(saved['version']))['snapshot']
        if saved['marks'] or saved['pending'] or plat!='xhs' or any(old.get(k)!=snap.get(k) for k in ('platform','material_ids','package_id','title','image_tags','media_sha256','hashtags','comment')):fail('编辑稿版本已改变')
        saved['pending_revision']=True
    active.update(key=key,platform=plat,initial=before['control'],prior_ops=before['ops'],prior_gate=before['platform'],runner=runner,end=time.monotonic()+300,version=ver['version_id'])
    try:
        if before['ops']=='manual':ops_api.leave_manual(ops_api.ConfirmIn(confirm='确认结束转人工'),request)
        if before['platform']!='paused':ss.call('/api/admin/platform-gate','PUT',dict(active_platform='paused',strict_mutex=True))
        if before['control']=='auto':ss.call(runner.prefix+'manual','POST',{})
        ss.call('/api/admin/platform-gate','PUT',dict(active_platform=plat,strict_mutex=True))
        with closing(ro('app.db')) as c:runner.binding=c.execute('select account_key from devices where id=1').fetchone()
        runner.guard()
        ss.call(runner.prefix+'view','POST',{'minutes':15})
        runner.view_opened=True
        thread=threading.Thread(target=watch,args=(key,),daemon=True);thread.start()
        if saved:
            if list(runner.binding)!=saved['binding']:fail('手机绑定已改变')
            runner.author=saved['author'];runner.preflight()
            if saved.get('pending_revision'):
                editor=fresh(runner)
                if not runner.find(editor,'一键成片') or not runner.next_buttons(editor):fail('需在预览页核对配文修订')
                audit('正文修订','相同图片、标题、话题与标记，尚未写入正文，冻结新版本')
            runner.profile_ok=saved['profile'];runner.evidence=saved['marks'];runner.pending_mark=saved['pending']
            runner.tag_ok=bool(runner.evidence) and [v['label'] for v in runner.evidence]==[v['text'] for v in snap['image_tags']]
            active.update(author=runner.author,initial=saved['initial'],prior_ops=saved['prior_ops'],prior_gate=saved['prior_gate'],attempted=True)
            HOLD.unlink()
            return '已恢复原版编辑稿，未重复推送或提交，需要重新核验发布页'
        msg=runner.phone('probe_'+plat,{'wait_ms':2600})
        audit('启动',str(msg['id']))
        return '已接管手机 1。请核对当前画面，进入本人主页。'
    except Exception:
        stop();raise
def fresh(r):
    rows,stamp=r.rows_after(time.time()-.15,timeout=12)
    if time.time()-stamp>5:fail('识别画面已过期')
    return rows
def nav27(rows,platform):
    bottom=[i for i in rows if i['y']>.875]
    if any(fc.norm(i['text']) in ('发作品','发布','下一步','发笔记','发布笔记','发送') for i in bottom):return False
    return (any('首页' in i['text'] and i['x']<.23 for i in bottom) and
            any(any(a in i['text'] for a in ('朋友','消息','我','消','购物','市集','逛逛')) and i['x']>.2 for i in bottom))
def stage(r,cmd,v):
    r.guard()
    if cmd=='probe':return str(r.phone('probe_'+r.platform,{'wait_ms':2600})['detail'])[:95]
    if cmd=='plus':
        rows=fresh(r)
        if not active.get('author') or not r.profile(rows) or not nav27(r.bottom(),r.platform):fail('请先回到已核实的本人主页')
        r.board(.501,.946)
        return '已点本人主页创作入口，请核对当前页面'
    if cmd=='home':
        rows=fresh(r)
        if not nav27(rows,r.platform) and not nav27(r.bottom(),r.platform):fail('未看到完整首页导航，未点按')
        if r.platform=='xhs':r.board(.889,.952)
        else:r.board(.90,.946)
        rows=r.fresh(1.45)
        if not r.find(rows,'编辑主页','编辑资料'):fail('未确认本人主页，请核对手机画面')
        return '已进入个人页，请核对显示名'
    if cmd=='check':
        rows=fresh(r)
        author=v.get('author','').strip()
        if not author:
            candidates=[z for z in rows if .055<z['y']<.34 and .04<z['x']<.63 and 2<=len(fc.norm(z['text']))<=32]
            return '请填写本人主页名称，可见文字 '+' / '.join(z['text'] for z in candidates[:7])
        r.author=author
        if not r.profile(rows):rows=fresh(r)
        if not r.profile(rows):fail('作者名或本人主页未匹配，请核对账号和显示名')
        r.preflight()
        active['author']=author
        return '本人主页、账号、媒体指纹通过'
    if cmd=='scan':
        return '屏幕文字　'+' / '.join(z['text'] for z in fresh(r))[:470]
    if cmd=='tap':
        x,y=float(v['x']),float(v['y'])
        if x>.65 and y<.16:fail('顶部提交区受保护，未点按')
        if .46<x<.99 and .835<y<.99:
            rows=fresh(r)
            allowed=[z for z in rows if fc.norm(z['text']) in ('下一步','下一步1','相册','我','从相册选择','完成') and abs(z.get('cx',z['x'])-x)<.085 and abs(z.get('cy',z['y'])-y)<.035]
            if .47<x<.53 and .90<y<.97 and r.author and r.profile(rows) and any('首页' in i['text'] and i['y']>.84 for i in rows):allowed=True
            if .86<x<.96 and .9<y<.97 and nav27(rows,r.platform):allowed=True
            if not allowed or any(z['y']>.82 and fc.norm(z['text']) in ('发布','发作品','发笔记','发布笔记','发送','投稿') for z in rows):fail('底部提交区受保护，未点按')
        if active.get('ready'):fail('画面已冻结，不能继续点按')
        return '已点按 #'+str(r.board(x,y)['id'])
    if cmd=='back':
        if active.get('ready'):fail('已核验发布页，不能后退')
        return '已返回 #'+str(r.phone('hid_back',{})['id'])
    if not active.get('author') or r.author!=active['author']:fail('先核对本人主页')
    if cmd=='reuse':
        if active.get('attempted') or not r.profile(fresh(r)):fail('请先在本人主页核对账号，勿重复操作')
        r.preflight()
        with closing(ro('app.db')) as c:
            last=c.execute("select id,status,detail, json_extract(payload,'$.filename') from commands where device_id=1 and action='push_media' order by id desc limit 1").fetchone()
        if not last or last[1]!='done' or '已存相册' not in last[2] or not last[3]:fail('缺少入册回执')
        # The media must be re-identified against the frozen original at selection.
        r.profile_ok=True;active['attempted']=True
        return '已确认本人，请进入创作入口。只选与本次原稿指纹匹配的首项'
    if cmd=='prepare':
        if active.get('attempted'):fail('已启动过准备，不重复推送')
        active['attempted']=True
        r.prepare()
        active['ready']=True
        return '准备完成，已核实仅自己可见，尚未提交'
    if cmd=='upload':
        if active.get('attempted'):fail('已推送，禁止重复')
        if not r.profile(fresh(r)):fail('需停在本人主页')
        r.preflight();r.profile_ok=True;active['attempted']=True
        source=r.material['file'].read_bytes()
        if hashlib.sha256(source).hexdigest()!=r.snapshot['media_sha256']:fail('媒体已变化')
        row=r.phone('push_media',dict(base64=base64.b64encode(source).decode('ascii'),filename='hid_'+r.job['job_id'][:12]+r.material['file'].suffix,mime=r.material['mime']))
        if '已存相册' not in row['detail']:fail('手机未确认已存相册')
        return '已存相册 #'+str(row['id'])
    if not r.profile_ok or not active.get('attempted'):fail('还未开始准备')
    if cmd=='album':
        r.album(fresh(r));return '请核对相册首项'
    if cmd=='select':
        r.select_media(fresh(r));return '已按素材指纹和画面选择'
    if cmd=='complete':
        r.complete_editor(fresh(r))
        active['ready']=True
        return '已复核编辑页，尚未发布'
    if cmd=='next':
        rows=fresh(r)
        if r.snapshot.get('image_tags') and not r.tag_ok and r.find(rows,'滤镜','裁切','裁剪','标记'):fail('需先完成原生标记')
        btns=r.next_buttons(rows)
        if len(btns)!=1 or fc.buttons(rows,('发布','发布笔记','发作品','发笔记')):fail('没有唯一的下一步')
        r.click_row(btns[0]);return '已点下一步'
    if cmd=='recheck' and r.platform=='xhs':
        mark=getattr(r,'pending_mark',None)
        if not mark:fail('没有待核验标记')
        evidence=getattr(r,'evidence',[])
        rows=fresh(r)
        if r.find(rows,'一键标记'):
            done=r.tag_done(rows)
            if len(done)!=1:fail('需先确认标记编辑页')
            if not any(fc.norm(mark['label']) in fc.norm(z['text']) for z in rows if .16<z['y']<.53):fail('标记输入还未读回，未按完成')
            r.click_row(done[0]);r.fresh(1.4)
        mark['prior']=[z['label'] for z in evidence]
        r.separate_tags(rows,mark)
        if not r.session.call('/api/admin/u2/markcheck','POST',mark).get('matched'):fail('未见全部标记和圆点')
        evidence.append(mark);r.evidence=evidence;r.pending_mark=None
        r.tag_ok=len(evidence)==len(r.snapshot['image_tags'])
        return '已确认标记 '+str(len(evidence))
    if cmd=='tag' and r.platform=='xhs':
        if getattr(r,'pending_mark',None):
            with r.app_ro() as c:
                last=c.execute('select action,status,detail from commands where device_id=1 order by id desc limit 1').fetchone()
            if not last or last['action']!='phone_paste' or last['status']!='failed' or 'ACTION_SET_TEXT' not in last['detail']:fail('请先复核上次标记，勿重复添加')
            import u2_verify
            rows=fresh(r)
            if not r.find(rows,'标记') or u2_verify.verify_label(r.latest,r.pending_mark['label']):fail('请复核上次标记')
            r.pending_mark=None
        if r.tag_ok:fail('已经完成标记')
        r.add_tag(fresh(r));return '标记和圆点已通过复核'
    if cmd=='private':
        r.choose_private(fresh(r));return '已核对仅自己可见'
    if cmd in ['title','body','both']:
        text={'title':r.snapshot['title'],'body':r.snapshot['final_text'],'both':r.snapshot['title']+'\n'+r.snapshot['final_text']}[cmd]
        rows=fresh(r)
        if not any(fc.norm(z['text']) in ('发布','发布笔记','发笔记','发作品','存草稿','话题','添加标题','添加作品描述','添加正文') for z in rows):fail('未确认作品编辑页，禁止粘贴')
        r.put(text);return '已粘贴并复核'
    if cmd=='verify':
        r.preflight()
        rows=fresh(r);r.check_final(rows,r.latest)
        active['ready']=True
        return '本人、标记、封面、文案、私密和提交按钮核验通过，尚未提交'
    fail('操作无效')
def private_sample(snap):
    with LOCK:
        r=active.get('runner')
        if not r or not (active.get('submitting') or active.get('run')) or not r.profile_ok or not r.tag_ok:return False
        if active.get('platform')!='xhs' or r.platform!='xhs' or r.device_id!=1 or r.visibility!='private' or r.author!=active.get('author'):return False
        d=cards()['xhs']
        if d.get('topic')!='F27 私密验收 示例标记' or snap.get('comment'):return False
        if any(snap.get(k)!=d[k] or r.snapshot.get(k)!=d[k] for k in ('platform','package_id','title','body','media_sha256','material_ids','hashtags','image_tags')):return False
        with closing(ro('line17/desk.db')) as c:
            return bool(c.execute("select 1 from assets where json_extract(info,'$.sha')=? and json_extract(info,'$.rights')='已核对' and json_extract(info,'$.scope')='BGO/小红书' and coalesce(json_extract(info,'$.quality'),'') not in ('blocked','review')",(d['media_sha256'],)).fetchone())
def guard_submission(body,version):
    if (DATA/'acceptance/F27/cards.json').is_file() and version['package_id'] in [i['package_id'] for i in cards().values()]:
        if not active.get('submitting') or active.get('version')!=body.version_id or body.request_key!='qa27-'+active['key'] or active.get('author')!=body.author or body.visibility!='private' or body.device_ids!=[1] or body.prepare_only:fail('测试稿仅供本机指定的私密单次验收')
def continue_verified(r):
    # Only the real, separately authorized one_click job may consume the held editor state.
    with LOCK:
        if not active.get('run') or r.job['client_token']!='content-auto-'+active['run']:return False
        old=active['runner']
        if not active.get('ready') or r.device_id!=1 or r.author!=old.author or r.job['version_id']!=active['version'] or r.platform!=old.platform or r.snapshot.get('prepare_only') is not False:fail('交接任务不一致，停止提交')
        r.expected_number=getattr(old,'expected_number','');r.binding=old.binding;r.profile_ok=old.profile_ok;r.tag_ok=old.tag_ok;r.view_opened=True
        r.preflight();rows=fresh(r);r.check_final(rows,r.latest)
        active['ready']=False
        return True
def readback(request):
    if active or HOLD.exists():fail('请先完成验收会话')
    before=idle();d=cards()['xhs']
    if before['ops']!='auto' or before['control']!='manual':fail('需 1 号机保持原人工接管，平台空闲')
    with closing(ro('content_auto_ext.db')) as c:
        c.row_factory=sqlite3.Row
        rows=c.execute("select r.* from content_runs r join package_versions v using(version_id) where v.package_id=? and r.mode='live' and prepare_only=0",(d['package_id'],)).fetchall()
    if len(rows)!=1 or rows[0]['state']!='unknown' or rows[0]['device_id']!=1:fail('仅允许回读刚刚提交且待核对的稿件')
    run=rows[0]
    with closing(ro('publish_ext.db')) as c:
        c.row_factory=sqlite3.Row
        j=c.execute("select * from publish_jobs where job_id=? and version_id=? and device_id=1 and state='unknown' and publish_attempted=1 and platform='xhs' and visibility='private'",(run['job_id'],run['version_id'])).fetchone()
        proof=c.execute("select executor_ref from publish_attempts where job_id=?",(run['job_id'],)).fetchone()
    if not j or j['author']!=run['author'] or not proof or not proof[0].startswith('command:'):fail('提交凭证不符')
    click=int(proof[0].split(':')[1])
    with closing(ro('app.db')) as c:
        prev=c.execute("select strftime('%s',started) from hid_u2_verify where id=? and device_id=1 and platform='xhs' and state='review' and expected='private'",(j['verification_id'],)).fetchone()
    if not prev or not 0<=time.time()-float(prev[0])<570:fail('回读已超时，请人工核对，禁止重复提交')
    if results()['xhs'].get('check')=='verified':fail('已补核验')
    ss=xhs_executor.BrowserSession(ops_api.MAIN);ss.authorize(request)
    r=xhs_executor.XhsExecutor(dict(j),ss,DATA/'app.db',DATA)
    if any(r.snapshot[k]!=d[k] for k in ('title','body','material_ids','media_sha256','image_tags','hashtags')):fail('冻结稿件已变化')
    key=uuid.uuid4().hex
    active.update(key=key,platform='xhs',initial=before['control'],prior_ops=before['ops'],prior_gate=before['platform'],author=r.author,runner=r,end=time.monotonic()+145)
    try:
        if before['platform']!='paused':ss.call('/api/admin/platform-gate','PUT',dict(active_platform='paused',strict_mutex=True))
        ss.call('/api/admin/platform-gate','PUT',dict(active_platform='xhs',strict_mutex=True))
        r.preflight()
        ss.call(r.prefix+'view','POST',{'minutes':3})
        r.view_opened=True
        rid=ss.call('/api/admin/u2/verify','POST',dict(device=1,platform='xhs',author=r.author,anchor=d['title'],goal='private',draft=0,pending_click=False,previous_check=j['verification_id'],previous_click=click))['id']
        r.verify_id=rid;active['reading']=rid
        HOLD.with_name('readback-'+run['run_id']+'.json').write_text(json.dumps(dict(verify=rid,previous=j['verification_id'],click=click,run=run['run_id'],version=run['version_id'],requested=time.time())),'utf8')
        threading.Thread(target=watch,args=(key,),daemon=True).start()
        def seek():
            try:r.open_latest()
            except Exception as ex:audit('回读定位',str(ex))
        threading.Thread(target=seek,daemon=True).start()
        return '正在回读本人私密作品，保留原记录，不重新提交'
    except Exception:
        stop();raise
def attach(router):
    @router.get('/qa27')
    def state():
        return status()
    @router.post('/qa27')
    def action(v:dict,request:Request):
        with LOCK:
            import line_dispatch29
            if line_dispatch29.active:fail('有 F29 设备任务，暂不允许独立验收')
            cmd=v.get('cmd','')
            try:
                if cmd=='readback':msg=readback(request)
                elif active.get('reading'):fail('回读中，禁止其他操作')
                elif cmd=='hold':
                    msg=hold()
                    return {**status(),'note':msg}
                elif cmd=='rejoin':msg=start(json.loads(HOLD.read_text('utf8'))['platform'],request,True)
                elif cmd=='restore':
                    if active or idle()['ops']!='auto' or health()['platform']!='paused':fail('当前不满足恢复条件')
                    client=xhs_executor.BrowserSession(ops_api.MAIN);client.authorize(request)
                    client.call('/api/admin/platform-gate','PUT',dict(active_platform='wechat',strict_mutex=True))
                    msg='已恢复验收前微信总闸'
                elif cmd=='start':msg=start(v.get('platform'),request)
                elif cmd=='end':return dict(**status_after_stop())
                else:
                    if not active or v.get('platform')!=active.get('platform'):fail('验收会话已结束或平台变化')
                    if active.get('run'):fail('等待本次回执，禁止重复操作')
                    active['end']=time.monotonic()+300;r=active['runner']
                    if active.get('ready') and cmd not in ('submit','scan','verify'):fail('已核验，禁止继续操作')
                    if cmd=='submit':
                        import content_auto_api as ca
                        if not active.get('ready') or v.get('ack')!='确认仅自己可见发布' or v.get('author')!=r.author:fail('请先核对稿件、作者与本次私密确认语')
                        r.preflight();r.check_final(fresh(r),r.latest)
                        active['submitting']=True
                        try:result=ca.one_click(ca.ImmediateIn(version_id=active['version'],device_ids=[1],dry_run=False,author=r.author,visibility='private',prepare_only=False,test_ack=v['ack'],request_key='qa27-'+active['key']),request)
                        finally:active.pop('submitting',None)
                        active['run']=result['run_ids'][0]
                        msg='已登记单次私密提交，等待平台回执，禁止重复'
                    else:msg=stage(r,cmd,v)
                active['note']=msg
                audit(cmd,msg if cmd!='scan' else '画面识别')
                return status()
            except Exception as ex:
                msg=str(getattr(ex,'detail',ex))[:350]
                if active:active['note']=msg
                audit('停止 '+cmd,msg)
                raise HTTPException(409,msg)
def status_after_stop():
    msg=stop()
    return {**status(),'note':msg}
