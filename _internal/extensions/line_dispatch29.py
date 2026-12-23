"""One authenticated gesture per selected route. Never replay a device job on restart."""
from contextlib import closing
import json,os,re,secrets,threading,time,sqlite3
from fastapi import Request
import ops_api, line_accept27 as qa, xhs_executor
from story_api import fail

ROOT=qa.DATA/'line17'/'dispatch29'
GATE='/api/admin/platform-gate'
DEVICE='/api/admin/devices/1/'
active={}
arms={}
local=threading.local()

def journal(key):
    if not re.fullmatch('[a-f0-9]{32}',key):fail('任务编号有误')
    return ROOT/(key+'.json')

def status(key):
    if active.get('id')==key:return dict(active['state'])
    p=journal(key)
    if not p.is_file():return None
    d=json.loads(p.read_text('utf8'))
    if d.get('active') and active.get('id')!=key:
        d.update(active=False,phase='interrupted',error='任务中断，请核对手机、总闸和回执。未自动重发')
    return d

def save(**fields):
    d=active['state']
    d.update(fields,updated=time.strftime('%Y-%m-%d %H:%M:%S'))
    p=journal(d['id'])
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),'utf8')
    for n in range(18):
        try:
            os.replace(tmp,p)
            break
        except PermissionError:
            if n>=17:raise
            time.sleep(min(.18,.015*(n+1)))

def baseline():
    s=qa.idle()
    if s['platform']!='paused' or s['control'] not in ('auto','manual'):fail('需平台暂停且 1 号机处于已知状态')
    with closing(qa.ro('app.db')) as c:
        if not c.execute("select 1 from devices where id=1 and account_key='account-1'").fetchone():fail('1 号机绑定已变化')
    return {k:s[k] for k in ('platform','ops','control')}

def accounts():
    proof=qa.results()
    names={}
    with closing(qa.ro('content_auto_ext.db')) as c:
        for target,x in qa.cards().items():
            if proof.get(target,{}).get('actual')!='private':continue
            v=c.execute("""select r.author,r.device_id,r.visibility,r.platform from content_runs r join package_versions v using(version_id)
                where v.package_id=? and r.mode='live' and prepare_only=0 order by r.rowid desc limit 1""",(x['package_id'],)).fetchone()
            if v and v[1:]==(1,'private',target) and v[0]:names[target]=v[0]
    return names

def arm(body:dict,request:Request):
    import content_auto_api as ca
    ca.require_login(request)
    if body.get('mode') not in ('prep','private') or body.get('device')!=1 or body.get('ack')!='临时接管1号机并恢复暂停':fail('请确认本次 1 号机接管方式')
    with qa.LOCK:
        if active or qa.active:fail('另一个真机任务尚未结束')
        old=baseline()
        names=accounts()
        if not names:fail('没有原测试账号的有效凭证')
        nonce=secrets.token_urlsafe(24)
        arms.clear()
        arms[nonce]=dict(mode=body['mode'],sample=body.get('sample') is True,before=old,names=names,expires=time.monotonic()+360)
        return dict(ticket=nonce,names=names,ttl=360)

def permitted_sample(t):
    import line_xhs27 as note
    s=active.get('state',{})
    if not (s.get('sample') and s.get('id')==t.get('id') and s.get('platform')=='xhs' and t['platform']=='xhs'
        and t.get('batch')==active.get('token') and t.get('example') and t.get('request29') and t.get('layers')
        and (t.get('internal_only') or (t.get('mode')==s['mode'] and t.get('device')==1))):return False
    sha=t['layers'][0]['sha']
    return sha in note.SCENES and sha!=qa.cards()['xhs']['media_sha256'] and note.valid(t['tags']) and not t.get('caption_unverified')

def owner():
    return bool(active.get('id') and getattr(local,'id',None)==active['id'])

def package_ok(package):
    return owner() and package['package_id']==active['state'].get('package') and package['client_token']=='line17-'+active['id']

def guard(body,version):
    # A dispatched version is never executable through a second tab, legacy console or stale ticket.
    with closing(qa.ro('line17/desk.db')) as c:
        row=c.execute("select id from tasks where json_extract(info,'$.package.id')=? and json_extract(info,'$.request29')=1",(version['package_id'],)).fetchone()
    if not row:return
    s=active.get('state',{})
    if not (owner() and s.get('id')==row[0] and body.request_key==s.get('key') and body.version_id==s.get('version')
            and body.device_ids==[1] and body.author==s['author'] and body.visibility=='private' and body.prepare_only==(s['mode']=='prep')):
        fail('F29 仅允许原任务执行一次，不得跨稿或重复提交')

def choose_app(r,rows):
    import io
    from PIL import Image
    if not r.find(rows,'选择要使用的应用程序','选择要使用的应用'):return rows
    im=Image.open(io.BytesIO(r.latest))
    w,h=im.size
    title='抖音' if r.platform=='douyin' else '小红书'
    for start in (.786,.71,.60):
        crop=im.crop((round(.124*w),round(start*h),round(.46*w),round(.972*h)))
        buf=io.BytesIO()
        crop.resize((crop.width*2,crop.height*2)).save(buf,'PNG')
        items=r.ocr(buf.getvalue())
        exact=[v for v in items if xhs_executor.clean(v['text'])==title]
        if len(exact)==1 and any(xhs_executor.clean(v['text'])==title+'2' and v['cy']>exact[0]['cy'] for v in items):
            r.board(.124+.336*exact[0]['cx'],start+(.972-start)*exact[0]['cy'])
            return r.fresh(2.5)
    fail('系统分身选择器未识别原应用，未选择其他账号')

def checkpoint(r,step):
    if not getattr(r,'dispatch29',False):return
    with closing(qa.ro('app.db')) as c:
        seq=c.execute('select max(id) from commands where device_id=1').fetchone()[0]
    data=dict(version=r.job['version_id'],time=time.time(),step=step,seq=seq,marks=getattr(r,'evidence',[]),pending=getattr(r,'pending_mark',None))
    p=ROOT/(active['id']+'.editor')
    p.write_text(json.dumps(data,ensure_ascii=False),'utf8')

def resume_editor(r):
    if not getattr(r,'dispatch29',False):return False
    p=ROOT/(active['id']+'.editor')
    if not p.exists():return False
    saved=json.loads(p.read_text('utf8'))
    with closing(qa.ro('app.db')) as c:
        seq=c.execute('select max(id) from commands where device_id=1').fetchone()[0]
    if (saved['version']!=r.job['version_id'] or seq!=saved['seq'] or not 0<=time.time()-saved['time']<=900):fail('编辑现场已变化或超时，禁止直接续传')
    rows=r.fresh(1.1)
    if r.profile(rows):return False
    r.profile_ok=True
    r.evidence=saved['marks'];r.pending_mark=saved['pending']
    r.tag_ok=bool(r.evidence) and [v['label'] for v in r.evidence]==[v['text'] for v in r.snapshot['image_tags']]
    return rows

def leave_detail(r,rows):
    if r.platform!='douyin':return rows
    clean=xhs_executor.clean
    text=''.join(clean(x['text']) for x in sorted(rows,key=lambda z:z['y']) if x['y']>.70)
    title=any(p.get('proof') and p.get('phase')=='verified' and p.get('platform')=='douyin'
        and p.get('author')==r.author and p.get('title') and clean(p['title']) in text
        for p in (json.loads(path.read_text('utf8')) for path in ROOT.glob('*.json')))
    if (title and clean(r.author) in text and '私密' in text and r.find(rows,'评论','收藏')
            and not r.find(rows,'发作品','存草稿','下一步')):
        r.phone('hid_back',{})
        rows=r.rows_after(time.time()+1.3)[0]
    if any(x['y']<.145 and clean(x['text'])=='私密作品' for x in rows) and not r.find(rows,'发作品','存草稿'):
        r.phone('hid_back',{})
        rows=r.rows_after(time.time()+1.4)[0]
    return rows

def navigate(r):
    if not r.job.get('client_token','').startswith('content-auto-'):return False
    with closing(qa.ro('content_auto_ext.db')) as c:
        row=c.execute("select request_key from content_runs where run_id=?",(r.job['client_token'].removeprefix('content-auto-'),)).fetchone()
    if not row or not str(row[0]).startswith('f29-'):return False
    s=active.get('state',{})
    if not (s.get('key')==row[0] and r.job['version_id']==s.get('version') and r.platform==s['platform']
            and r.device_id==1 and r.author==s['author'] and r.visibility=='private' and r.binding==('account-1',)
            and r.snapshot.get('prepare_only')==(s['mode']=='prep')):fail('真机任务不匹配，拒绝接管')
    r.expected_number=qa.cards()[r.platform].get('number','')
    r.guard()
    r.dispatch29=True
    r.local_ocr29=True
    held=resume_editor(r)
    if isinstance(held,list):return held
    rows=leave_detail(r,r.fresh(.7))
    target='抖音' if r.platform=='douyin' else '小红书'
    for n in range(6):
        if r.profile(rows):break
        if r.find(rows,'使用其他应用') and r.find(rows,'仅此一次','仅这一次') and r.find(rows,'始终'):
            exact=any(xhs_executor.clean(z['text'])=='使用'+target+'完成操作' for z in rows)
            once=[z for z in rows if xhs_executor.clean(z['text']) in ('仅此一次','仅这一次')]
            if exact and len(once)==1:
                r.click_row(once[0])
                rows=r.rows_after(time.time()+2)[0]
                break
            if n>=2:fail('其他应用仍在请求选择，保留现场')
            r.phone('hid_back',{})
            rows=r.rows_after(time.time()+1.3)[0]
            continue
        if r.find(rows,'选择要使用的应用程序','选择要使用的应用'):
            if r.find(rows,target):
                rows=choose_app(r,rows)
                break
            if r.find(rows,'小红书','抖音'):
                r.phone('hid_back',{})
                rows=r.rows_after(time.time()+1.2)[0]
                continue
            fail('未识别系统应用选择列表，未操作')
        r.phone('probe_'+r.platform,{'wait_ms':2600})
        rows=r.rows_after(time.time()+1.3)[0]
        if not r.find(rows,'使用其他应用','选择要使用的应用'):break
    if r.find(rows,'使用其他应用','选择要使用的应用'):fail('系统选择器尚未关闭，未点击任何发布控件')
    rows=leave_detail(r,rows)
    if not r.profile(rows):
        if not (qa.nav27(rows,r.platform) or qa.nav27(r.bottom(),r.platform)):
            rows=r.fresh(1.6)
            if not (qa.nav27(rows,r.platform) or qa.nav27(r.bottom(),r.platform)):fail('未确认平台底栏，请核对手机是否停在编辑器或弹窗')
        r.open_owner_tab()
        rows=r.fresh(1.8)
        if not r.profile(rows):rows=r.fresh(1.5)
    if not r.profile(rows):fail('本人主页、显示名或绑定账号未通过')
    return True

def restore(session,before,plat):
    errors=[]
    with ops_api.STATE_LOCK:
        try:
            cur=qa.health()
            if cur['platform']==plat:session.call(GATE,'PUT',dict(active_platform='paused',strict_mutex=True))
            if qa.health()['platform']!='paused':raise RuntimeError('总闸已被接管，未覆盖外部设置')
            if before['control']=='auto' and qa.health()['control']=='manual' and not ops_api.is_manual():
                # The main resume endpoint also invokes the chat app. Restore only our own lease.
                with closing(sqlite3.connect((qa.DATA/'app.db').as_uri()+'?mode=rw',uri=True,timeout=5)) as c:
                    c.execute('begin immediate')
                    changed=c.execute("""update devices set control_mode='auto' where id=1 and control_mode='manual' and account_key='account-1'
                         and exists(select 1 from settings where key='platform_gate' and json_extract(value,'$.active_platform')='paused')
                         and not exists(select 1 from assignments where device_id=1 and status in ('pending','held','scheduled','running'))""").rowcount
                    if changed!=1:raise RuntimeError('设备控制状态发生变化，保留现场')
                    c.commit()
        except Exception as e:errors.append(str(e)[:160])
        if before['ops']=='manual' and not ops_api.is_manual():
            ops_api.write_state('manual','partial' if errors else 'ok','F29 私密任务结束，恢复人工锁')
            ops_api.event('finish_f29','auto','manual','本次设备任务已收尾')
    cur=qa.health()
    for k,v in before.items():
        if cur[k]!=v:errors.append(k+' 未恢复')
    return '、'.join(errors) or '已复核平台暂停、全局模式及 1 号机控制状态'

def wait_run(run):
    import content_auto_api as ca,publish_api
    end=time.monotonic()+540
    last=''
    while time.monotonic()<end:
        with ca.db() as c:r=dict(c.execute("select * from content_runs where run_id=?",(run,)).fetchone())
        j=publish_api.get_job(r['job_id']) if r['job_id'] else None
        stage=j['state'] if j else r['state']
        if stage!=last:
            last=stage
            msg={'queued':'已排队','preparing':'手机核对账号、选材并填写文案','ready_to_publish':'已核对私密范围','publishing':'已登记发布尝试，禁止重复提交','verifying':'等待作品详情双帧核验'}.get(stage,'正在核对本稿结果')
            save(phase=stage,message=msg,job=r['job_id'],attempted=bool(j and j['publish_attempted']))
        if r['state'] not in ('queued','submitted','running','claimed'):
            with closing(qa.ro('publish_ext.db')) as cx:
                if not cx.execute('select 1 from device_locks where job_id=?',(r['job_id'],)).fetchone():return r
        time.sleep(.8)
    fail('真机执行超时，须核对回执，禁止重发')

def worker(request,session,before):
    import line_api as api,content_auto_api as ca
    s=active['state']
    key=local.id=s['id']
    switched=False
    try:
        end=time.monotonic()+420
        while time.monotonic()<end:
            with api.b.db() as c:t=api.read(c,key)
            if t['auto']['status'] not in ('queued','running','retrying'):break
            time.sleep(.8)
        if t['auto']['status']!='completed':fail(t['auto'].get('message') or '本机未通过，真机未启动')
        save(phase='stage',message='核对授权、成片指纹和当前稿件')
        if baseline()!=before:fail('生成期间控制状态已变化，请先核对')
        if not t.get('package'):api.apply(dict(op='stage26',id=key,rev=t['rev'],device=1,mode=s['mode'],confirm=True))
        t=api.detail(key)
        save(package=t['package']['id'],title=t['copy']['title'],sha=t['result']['sha'],example=bool(t.get('example')))
        ver=ca.confirm_version(ca.ConfirmIn(package_id=s['package']),request)['version']
        save(version=ver['version_id'],phase='frozen',message='本稿已冻结，正在核对设备')
        if accounts().get(s['platform'])!=s['author'] or baseline()!=before:fail('账号凭证或设备状态有变化，未下发')
        switched=True
        if before['ops']=='manual':ops_api.leave_manual(ops_api.ConfirmIn(confirm='确认结束转人工'),request)
        if before['control']=='auto':session.call(DEVICE+'manual','POST',{})
        if ops_api.is_manual() or qa.health()['platform']!='paused':fail('总闸状态变化，停止接管')
        session.call(GATE,'PUT',dict(active_platform=s['platform'],strict_mutex=True))
        prep=s['mode']=='prep'
        body=ca.ImmediateIn(version_id=s['version'],device_ids=[1],dry_run=False,author=s['author'],visibility='private',
            prepare_only=prep,test_ack='确认仅准备' if prep else '确认仅自己可见发布',request_key=s['key'])
        run=ca.one_click(body,request)['run_ids'][0]
        s['run']=run
        result=wait_run(run)
        receipt=next((r for r in api.detail(key)['receipts'] if r['run_id']==run),{})
        if prep and result['state']=='prepared':save(phase='prepared',message='仅准备完成，未点击发布')
        elif not prep and receipt.get('state')=='verified' and receipt.get('verification_id'):
            save(phase='verified',message='已核验本稿私密作品及双帧凭证',proof=receipt['verification_id'])
        elif result['state']=='unknown' and not prep and not ops_api.is_manual() and qa.health()['platform']=='paused':
            session.call(GATE,'PUT',dict(active_platform=s['platform'],strict_mutex=True))
            read_only(session,s,result)
        else:fail(result['error'] or receipt.get('note') or '无有效回执，禁止重发')
    except Exception as exc:
        save(phase='stopped',error=str(getattr(exc,'detail',exc))[:400],message='自动执行停止')
    finally:
        try:
            cleanup=restore(session,before,s['platform']) if switched else '未切换平台'
        except Exception as e:cleanup='收尾需复核 '+str(e)[:180]
        try:save(active=False,cleanup=cleanup)
        finally:
            with qa.LOCK:active.clear()

def start(body:dict,request:Request):
    import line_api as api, content_auto_api as ca
    ca.require_login(request)
    with qa.LOCK:
        if active or qa.active:fail('已有设备任务，禁止并发接管')
        opt=arms.pop(str(body.get('ticket','')),None)
        if not opt or time.monotonic()>opt['expires']:fail('单次执行授权无效或已过期，请重新选择执行方式')
        board,plat=api.route_input(body)
        target='xhs' if plat=='xhs' else 'douyin'
        if not opt['names'].get(target) or opt['mode']!=body.get('mode'):fail('账号或执行方式未匹配')
        if baseline()!=opt['before']:fail('控制状态已变化')
        session=xhs_executor.BrowserSession(ops_api.MAIN)
        session.authorize(request)
        v={k:body[k] for k in ('token','board','platform','base_sha','candidate','ai_bundle','ai') if k in body}
        v.update(op='create',auto=True,qty=1)
        with api.mutex:
            with api.b.db() as c:
                if c.execute('select 1 from tasks where batch=?',(v['token'],)).fetchone():fail('同一生产请求已存在，请核对任务队列')
            local.creating=True
            try:res=api.apply(v)
            finally:local.creating=False
        key=res['id']
        active.update(id=key,token=v['token'],state=dict(id=key,key='f29-'+key,active=True,platform=target,mode=opt['mode'],sample=target=='xhs' and opt['sample'],
                      author=opt['names'][target],phase='local',message='正在本机生成和验片',before=opt['before']))
        try:
            save()
            threading.Thread(target=worker,args=(request,session,opt['before']),name='factory-f29',daemon=True).start()
        except Exception:
            active.clear()
            raise
        return res

def retry(body:dict,request:Request):
    import line_api as api,content_auto_api as ca
    ca.require_login(request)
    with qa.LOCK:
        if active or qa.active:fail('已有真机任务')
        key=body['id']
        s=status(key)
        if not s or s.get('active') or s.get('attempted') or s.get('phase')!='stopped' or s.get('mode')!='private' or body.get('ack')!='本稿未点击，继续仅自己可见':fail('本稿不可继续')
        t=api.detail(key)
        if not t.get('request29') or t.get('state')!='待确认稿' or s.get('package')!=t['package']['id'] or s['sha']!=t['result']['sha'] or t.get('result_error'):fail('成片状态已改变')
        if s.get('example') and not body.get('sample'):fail('本次需确认示例资料')
        old=baseline()
        if accounts().get(s['platform'])!=s['author'] or old!=s['before']:fail('账号或控制状态变化')
        with closing(qa.ro('publish_ext.db')) as c:
            for receipt in t.get('receipts',[]):
                job=receipt['job_id']
                if (receipt['state']!='failed' or not job or not c.execute("select 1 from publish_jobs where job_id=? and publish_attempted=0 and state='failed'",(job,)).fetchone()
                    or (c.execute('select 1 from publish_attempts where job_id=?',(job,)).fetchone()
                        and not c.execute("select 1 from publish_attempts a join publish_events e using(job_id) where a.job_id=? and a.executor_ref='' and e.from_state='unknown' and e.to_state='failed' and e.detail like 'F29_PRECLICK_EXPIRED %' and a.detail like '%最终画面过期'",(job,)).fetchone())):fail('存在已提交、结果未知或缺证记录，禁止重发')
        session=xhs_executor.BrowserSession(ops_api.MAIN)
        session.authorize(request)
        s.setdefault('previous',[]).append({k:s.pop(k,None) for k in ('job','run','error','cleanup','updated')})
        s.update(key='f29-'+key+'-'+secrets.token_hex(5),active=True,phase='stage',message='恢复同稿，重新核对手机')
        active.update(id=key,token=t['batch'],state=s)
        try:
            save()
            threading.Thread(target=worker,args=(request,session,old),name='factory-f29-retry',daemon=True).start()
        except Exception:
            active.clear()
            raise
        return dict(id=key)

def display(d):
    if not d:return ''
    if d.get('active'):return '自动生产中' if d.get('phase')=='local' else '真机执行中'
    if d.get('phase')=='verified' and d.get('proof'):return '私密已核验'
    if d.get('phase')=='prepared':return '仅准备未提交'
    return '结果待核对' if d.get('attempted') else '未提交 · 已停止'

def read_only(session,s,result):
    import line_delivery26 as delivery,publish_api
    from pathlib import Path
    r0=dict(result)
    j=dict(publish_api.get_job(r0['job_id']))
    if (r0['version_id']!=s['version'] or j['version_id']!=s['version'] or r0['run_id']!=s['run'] or r0['state']!='unknown'
        or r0['prepare_only'] or j['state']!='unknown' or j['client_token']!='content-auto-'+s['run'] or not j['publish_attempted']
        or j['visibility']!='private' or j['platform']!=s['platform'] or j['device_id']!=1 or j['author']!=s['author']):fail('不符合本稿回读条件')
    with closing(qa.ro('publish_ext.db')) as c:
        rec=c.execute('select executor_ref from publish_attempts where job_id=?',(j['job_id'],)).fetchone()
    if not rec or not re.fullmatch('command:[0-9]+',rec[0]):fail('未取得唯一发布点击回执')
    click=int(rec[0].split(':')[1])
    with closing(qa.ro('app.db')) as c:
        prior=c.execute("select strftime('%s',started) from hid_u2_verify where id=? and state='review' and platform=? and device_id=1 and expected='private' and actual in ('','private')",(j['verification_id'],j['platform'])).fetchone()
    if not prior or not 0<=time.time()-float(prior[0])<570:fail('补核验须在提交后 9 分半内开始')
    if delivery.supplementary(r0,qa.DATA):fail('本稿已有有效补核验')
    r=xhs_executor.XhsExecutor(j,session,qa.DATA/'app.db',qa.DATA)
    r.expected_number=qa.cards()[r.platform].get('number','')
    r.local_ocr29=True
    if r.snapshot['media_sha256']!=s['sha'] or r.snapshot['title']!=s['title']:fail('稿件已变化，禁止回读')
    r.preflight()
    if r.binding!=('account-1',):fail('手机已换绑')
    r.guard()
    try:
        session.call(DEVICE+'view','POST',{'minutes':3})
        r.view_opened=True
        r.last_command_at=time.time()
        rid=session.call('/api/admin/u2/verify','POST',dict(device=1,platform=r.platform,author=r.author,anchor=s['title'],goal='private',draft=0,pending_click=False,previous_check=j['verification_id'],previous_click=click))['id']
        r.verify_id=rid
        target=qa.DATA/'acceptance/F27'/('readback-'+s['run']+'.json')
        target.write_text(json.dumps(dict(verify=rid,previous=j['verification_id'],click=click,run=s['run'],version=s['version'],requested=time.time())),'utf8')
        save(phase='verifying',attempted=True,message='正在补核验作品详情，不重新发布',original=j['verification_id'])
        r.open_latest()
        r.verification()
        proof=delivery.supplementary(r0,qa.DATA)
        if not proof:fail('补核验未取得匹配凭证，请人工核对，禁止重发')
        save(phase='verified',proof=proof['verification_id'],message=proof['note'],error='')
    finally:r.cleanup()

def check_worker(session,run,before):
    s=active['state']
    try:
        if baseline()!=before:fail('现场已变化')
        session.call(GATE,'PUT',dict(active_platform=s['platform'],strict_mutex=True))
        read_only(session,s,run)
    except Exception as exc:save(phase='stopped',error=str(getattr(exc,'detail',exc))[:320])
    finally:
        try:save(active=False,cleanup=restore(session,before,s['platform']))
        finally:
            with qa.LOCK:active.clear()

def recheck(body:dict,request:Request):
    import content_auto_api as ca,line_api as api
    ca.require_login(request)
    with qa.LOCK:
        if active or qa.active:fail('已有真机任务')
        key=body['id']
        s=status(key)
        before=baseline()
        if before['ops']!='auto' or before['control']!='manual':fail('独立补核验需在暂停下保持人工接管 1 号机')
        if not s or s['active'] or not s.get('attempted') or s.get('proof') or s['mode']!='private':fail('无待核验的私密稿')
        with ca.db() as c:run=dict(c.execute("select * from content_runs where run_id=? and state='unknown'",(s['run'],)).fetchone() or {})
        if not run:fail('当前执行记录不允许补核验')
        t=api.detail(key)
        session=xhs_executor.BrowserSession(ops_api.MAIN)
        session.authorize(request)
        s.update(active=True,phase='verifying',message='正在回读本稿，未重新提交')
        active.update(id=key,token=t['batch'],state=s)
        try:
            save()
            threading.Thread(target=check_worker,args=(session,run,before),daemon=True).start()
        except Exception:
            active.clear()
            raise
        return dict(id=key)

def attach(router):
    router.post('/retry29')(retry)
    router.post('/recheck29')(recheck)
    router.post('/arm29')(arm)
    router.post('/dispatch29')(start)
