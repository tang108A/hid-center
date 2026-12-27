"""WeChat W31. Safety gates only: it can hold, stop, verify the home page and explain. It never sends.

Rules live in SQLite triggers because the compiled main program creates the work.
Holding and pausing need this service alive (w31_alive), so a stopped or rolled-back
extension can never leave the main program waiting on a command nobody will release.
"""
import json,sqlite3
from contextlib import closing

VERSION='20261226-W31'
HOME='微信会话列表已回到顶部'
NOW="strftime('%Y-%m-%d %H:%M:%f','now')"
UNCLAIMED='排队超时，设备未领取（投递 0 次）。请检查手机领任务服务和绑定'
UNKNOWN='已领取，执行结果未知。请人工核验，不要重发'
STUCK='未确认回到微信首页，本机自动接待已暂停，请人工核对手机'
FIRST='首次来信，尚未核实是否免打扰或屏蔽，未打开聊天'
HOLD_LIMIT=90;CLAIM_LIMIT=200 # phone app 1.6.6 cools down for up to 180 s after three failures
TRIES=2;RETRY_WAIT=5
# WeChat's own notices. Matched on the whole fixed sentence, so a person quoting a word is not caught.
NOTICE="""(trim({0}) like '我通过了你的朋友验证请求，现在我们可以%' or trim({0})='我通过了你的朋友验证请求'
 or trim({0})='可添加为朋友' or trim({0})='请求添加你为朋友'
 or (trim({0}) like '你已添加了%' and ({0} like '%打招呼的消息%' or {0} like '%可以开始聊天%'))
 or trim({0}) like '以上是打招呼的%' or trim({0}) like '%开启了朋友验证，你还不是%朋友%'
 or trim({0}) like '消息已发出，但被对方拒收了%')"""
KNOWN="""(exists(select 1 from contact_states s where s.account_key is new.account_key and trim(s.contact)=trim(new.contact))
 or exists(select 1 from w31_known k where k.account=coalesce(new.account_key,'') and k.name=trim(new.contact))
 or exists(select 1 from w30_greet g where g.account is new.account_key and g.name=trim(new.contact)))"""
ALIVE="exists(select 1 from w31_alive where julianday('now')-julianday(at)<30.0/86400)"
STEP="new.action='wechat' and json_valid(new.payload) and json_extract(new.payload,'$.operation')"

def connect(path):
    c=sqlite3.connect(path,timeout=10);c.row_factory=sqlite3.Row
    return c

def triggers():
    unconfirmed=lambda dev,why,asg:f"""insert into w31_page(device,state,since,reason,assignment,check_cmd,tries,next_at)
        values({dev},'unconfirmed',{NOW},'{why}',{asg},null,0,'')
        on conflict(device) do update set state='unconfirmed',since=excluded.since,reason=excluded.reason,
        assignment=excluded.assignment,check_cmd=null,tries=0,next_at='' where w31_page.state<>'stuck';"""
    last="(select c.delivery_count from commands c where c.assignment_id={0} and c.status in ('queued','delivered','cancelled') order by c.id desc limit 1)"
    word=lambda asg:f"case when coalesce({last.format(asg)},0)=0 then '{UNCLAIMED}' else '{UNKNOWN}' end"
    return dict(
    w31_notice=f"""after insert on inbox_items when new.kind in ('text','unknown') and {NOTICE.format('new.text')} begin
        insert or ignore into w30_events(inbox_id,kind,device,account,name,state)
          values(new.id,'notice',new.device_id,new.account_key,trim(new.contact),'archived');
        update inbox_items set status='skipped' where id=new.id; end""",
    w31_first=f"""after insert on inbox_items when new.kind in ('text','image','note') and new.status='queued'
        and coalesce((select value from w31_config where key='first_contact'),'hold')='hold'
        and not {NOTICE.format('new.text')} and not (new.kind='text' and instr(replace(replace(replace(replace(replace(trim(new.text),' ',''),char(9),''),char(10),''),char(13),''),'　',''),'8877进群')>0)
        and not {KNOWN} begin
        insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(new.id,'{FIRST}',new.status);
        update inbox_items set status='manual' where id=new.id and status in ('queued','manual'); end""",
    w31_back=f"""after update of status on commands when new.action='hid_back' and new.status='done' and old.status<>'done'
        begin {unconfirmed('new.device_id','返回键已发出，还没有页面证据','new.assignment_id')} end""",
    w31_finish=f"""after update of status on assignments when old.status='running' and new.status in ('success','failed','cancelled')
        and exists(select 1 from commands where assignment_id=new.id and action='wechat' and delivery_count>0)
        begin {unconfirmed('new.device_id','上一个微信任务已结束，还没有页面证据','new.id')} end""",
    w31_home=f"""after update of status on commands when {STEP}='scroll_home_top' and new.status='done' and old.status<>'done'
        and new.detail='{HOME}' and exists(select 1 from w31_page where device=new.device_id and state<>'home' and since<=new.created_at)
        begin
        insert into w31_log(device,assignment,event,detail) select device,assignment,'home',new.detail from w31_page where device=new.device_id;
        update w31_page set state='home',since={NOW},reason=new.detail,check_cmd=null,tries=0,next_at='' where device=new.device_id; end""",
    w31_hold=f"""after insert on commands when {STEP} in ('open_inbox','accept_friend') and new.status='queued' and {ALIVE}
        and exists(select 1 from w31_page where device=new.device_id and state='unconfirmed')
        begin update commands set status='w31_hold',detail='等待确认微信首页' where id=new.id and status='queued'; end""",
    w31_pause=f"""after insert on commands when {STEP} in ('open_inbox','accept_friend') and {ALIVE}
        and exists(select 1 from w31_page where device=new.device_id and state='stuck')
        begin
        update commands set status='cancelled',detail='{STUCK}' where id=new.id;
        update assignments set status='cancelled',stop_repeat=1,last_error='{STUCK}' where id=new.assignment_id;
        insert or ignore into hid_u2_review(inbox_id,reason,prior_status) select inbox_id,'{STUCK}','queued' from assignments where id=new.assignment_id and inbox_id is not null;
        update inbox_items set status='manual' where id=(select inbox_id from assignments where id=new.assignment_id) and status in ('queued','doing'); end""",
    w31_exclusive=f"""after insert on commands when {STEP} in ('open_inbox','accept_friend') and new.status='queued'
        and exists(select 1 from chat_groups g join campaigns p on p.id=g.campaign_id
          where g.device_id=new.device_id and p.status='active' and g.status in ('pending','running'))
        begin
        update commands set status='cancelled',detail='群发期间不打开聊天' where id=new.id;
        update assignments set status='cancelled',stop_repeat=1,last_error='群发期间收到，已留存待人工处理' where id=new.assignment_id;
        insert or ignore into hid_u2_review(inbox_id,reason,prior_status) select inbox_id,'群发期间收到，已留存待人工处理','queued' from assignments where id=new.assignment_id and inbox_id is not null;
        update inbox_items set status='manual' where id=(select inbox_id from assignments where id=new.assignment_id) and status in ('queued','doing'); end""",
    w31_words=f"""after update of last_error on assignments when new.last_error='多次投递仍无回执'
        begin update assignments set last_error={word('new.id')} where id=new.id; end""",
    w31_words_group=f"""after update of last_error on chat_groups when new.last_error='多次投递仍无回执'
        begin update chat_groups set last_error={word("(select max(id) from assignments where chat_group_id=new.id)")} where id=new.id; end""")

def install(path):
    """Idempotent. Call after wechat_flow30.install, which owns w30_events and w30_greet."""
    with closing(connect(path)) as c,c:
        c.execute('begin immediate')
        for sql in (
            "create table if not exists w31_alive(id integer primary key check(id=1),at text)",
            "create table if not exists w31_config(key text primary key,value text)",
            """create table if not exists w31_known(account text not null,name text not null,device integer,
               at text default current_timestamp,primary key(account,name))""",
            """create table if not exists w31_page(device integer primary key,state text not null,since text not null,
               reason text,assignment integer,check_cmd integer,tries integer default 0,next_at text default '')""",
            f"""create table if not exists w31_log(id integer primary key autoincrement,device integer,assignment integer,
               event text,detail text,at text default ({NOW}))"""):c.execute(sql)
        for name,body in triggers().items():
            c.execute(f'drop trigger if exists {name}');c.execute(f'create trigger {name} {body}')
        # A restart is not proof of anything: whatever was confirmed before must be read again.
        c.execute(f"update w31_page set state='unconfirmed',since={NOW},reason='扩展重启，需重新核对',check_cmd=null,tries=0,next_at='' where state='home'")
        c.execute("update w31_page set check_cmd=null")
        for r in c.execute("select id from commands where status='w31_hold'").fetchall():drop_hold(c,r['id'],'扩展重启，未打开聊天')
        c.execute(f"insert or replace into w31_alive values(1,{NOW})")

def uninstall(path):
    """For rollback. Removes the W31 triggers and frees anything still held. Tables stay as history."""
    with closing(connect(path)) as c,c:
        c.execute('begin immediate')
        if c.execute("select 1 from sqlite_master where name='w31_page'").fetchone():
            for r in c.execute("select id from commands where status='w31_hold'").fetchall():drop_hold(c,r['id'],'版本回退，未打开聊天')
        for r in c.execute("select name from sqlite_master where type='trigger' and name like 'w31\\_%' escape '\\'").fetchall():
            c.execute(f'drop trigger "{r["name"]}"')

def drop_hold(c,ident,why):
    row=c.execute("select assignment_id from commands where id=? and status='w31_hold'",(ident,)).fetchone()
    if not row:return
    aid=row['assignment_id']
    c.execute("update commands set status='cancelled',detail=?,finished_at=current_timestamp where id=?",(why,ident))
    c.execute("update w30_events set state='stopped' where assignment=? and kind='friend'",(aid,))
    c.execute("update assignments set status='cancelled',stop_repeat=1,last_error=? where id=? and status in ('running','scheduled','pending','held')",(why,aid))
    item=c.execute("select inbox_id from assignments where id=?",(aid,)).fetchone()
    if item and item['inbox_id']:
        c.execute("insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(?,?,'queued')",(item['inbox_id'],why))
        c.execute("update inbox_items set status='manual' where id=? and status in ('queued','doing')",(item['inbox_id'],))

def stuck(c,page,detail):
    c.execute("insert into w31_log(device,assignment,event,detail) values(?,?,'stuck',?)",(page['device'],page['assignment'],detail))
    c.execute(f"update w31_page set state='stuck',since={NOW},reason=?,check_cmd=null where device=?",(detail,page['device']))
    for r in c.execute("select id from commands where device_id=? and status='w31_hold'",(page['device'],)).fetchall():drop_hold(c,r['id'],STUCK)

def step(c,page,active):
    dev=page['device']
    d=c.execute("select * from devices where id=?",(dev,)).fetchone()
    fresh=d and c.execute("select ?>=datetime('now','-45 seconds')",(d['phone_last_seen'] or '',)).fetchone()[0]
    usable=active and d and d['enabled'] and d['control_mode']=='auto'
    check=c.execute("select *,(julianday('now')-julianday(created_at))*86400 age from commands where id=?",(page['check_cmd'],)).fetchone() if page['check_cmd'] else None
    if check and check['status']=='queued' and not check['delivery_count'] and (not usable or check['age']>CLAIM_LIMIT):
        c.execute("update commands set status='cancelled',detail=?,finished_at=current_timestamp where id=? and status='queued'",(UNCLAIMED,check['id']))
        if usable:stuck(c,page,UNCLAIMED);return
    if not usable:
        for r in c.execute("select id from commands where device_id=? and status='w31_hold'",(dev,)).fetchall():drop_hold(c,r['id'],'微信闸未开或已人工接管，未打开聊天')
        if check:c.execute("update w31_page set check_cmd=null where device=?",(dev,))
        return
    if check:
        if check['status'] in ('queued','delivered'):return
        if c.execute("select 1 from sqlite_master where name='w35_home'").fetchone() and c.execute("select 1 from w35_home where cmd=?",(check['id'],)).fetchone():return
        # Only a matching home receipt may proceed.
        tries=page['tries']+1;detail=(check['detail'] or '没有返回页面信息')[:200]
        if tries>=TRIES:stuck(c,page,detail)
        else:c.execute(f"update w31_page set check_cmd=null,tries=?,reason=?,next_at=strftime('%Y-%m-%d %H:%M:%f','now','+{RETRY_WAIT} seconds') where device=?",(tries,detail,dev))
        return
    if c.execute("""select 1 from chat_groups g join campaigns p on p.id=g.campaign_id where g.device_id=?
            and p.status='active' and g.status in ('running','pending')""",(dev,)).fetchone():return
    if not fresh or c.execute(f"select ?>{NOW}",(page['next_at'] or '',)).fetchone()[0]:return
    if c.execute("select 1 from commands where device_id=? and status in ('queued','delivered')",(dev,)).fetchone():return
    if c.execute("""select 1 from assignments a where a.device_id=? and a.status='running'
          and not exists(select 1 from commands where assignment_id=a.id and status='w31_hold')""",(dev,)).fetchone():return
    payload=dict(binding_id=d['id'],account_key=d['account_key'],account_name=d['account_name'],screen_w=d['screen_w'],screen_h=d['screen_h'],operation='scroll_home_top')
    # The phone app does the navigation. On a page it cannot read, 1.6.6 presses Back at most six times, then reports failure.
    cmd=c.execute(f"""insert into commands(device_id,assignment_id,target,action,payload,status,step_index,detail,created_at,delivery_count)
        values(?,null,'phone','wechat',?,'queued',-1,'',{NOW},0)""",(dev,json.dumps(payload,ensure_ascii=False))).lastrowid
    c.execute("update w31_page set check_cmd=? where device=?",(cmd,dev))

def tick(path,active):
    with closing(connect(path)) as c,c:
        c.execute('begin immediate')
        c.execute(f"insert or replace into w31_alive values(1,{NOW})")
        for page in c.execute("select * from w31_page where state='unconfirmed'").fetchall():step(c,page,active)
        for r in c.execute("""select q.id,q.device_id,(julianday('now')-julianday(q.created_at))*86400 age,p.state,i.id inbox,
              exists(select 1 from w30_blocked b where b.id=i.id) blocked
              from commands q left join w31_page p on p.device=q.device_id left join assignments a on a.id=q.assignment_id
              left join inbox_items i on i.id=a.inbox_id where q.status='w31_hold'""").fetchall():
            if r['blocked']:drop_hold(c,r['id'],'联系人已静默，未打开聊天')
            elif r['age']>HOLD_LIMIT:drop_hold(c,r['id'],'等待首页确认超时，未打开聊天')
            elif r['state']=='home':c.execute("update commands set status='queued',detail='' where id=?",(r['id'],))
        c.execute("delete from w31_log where id<(select max(id)-5000 from w31_log)")

def home(path,device):
    """True when no page is in doubt. Used before a new friend job is created."""
    with closing(connect(path)) as c:
        r=c.execute("select state from w31_page where device=?",(device,)).fetchone()
    return not r or r['state']=='home'

def recheck(path,device):
    with closing(connect(path)) as c,c:
        if not c.execute(f"update w31_page set state='unconfirmed',since={NOW},reason='人工要求重新核对',check_cmd=null,tries=0,next_at='' where device=? and state='stuck'",(device,)).rowcount:
            raise ValueError('这台设备没有被暂停')
        c.execute("insert into w31_log(device,event,detail) values(?,'recheck','人工要求重新核对')",(device,))

def decide(path,inbox,action):
    """Operator decision on a held first message. The old message is never replayed."""
    with closing(connect(path)) as c,c:
        c.execute('begin immediate')
        i=c.execute("select * from inbox_items where id=?",(inbox,)).fetchone()
        name=(i['contact'] or '').strip() if i else '';acc=(i['account_key'] or '').strip() if i else ''
        if not i or not name or name in ('微信','WeChat','未知联系人'):raise ValueError('联系人不明确，不能登记')
        if not acc:raise ValueError('来信没有绑定账号，不能登记')
        if action=='allow':
            if c.execute("select 1 from w30_silent where account_key=? and name=?",(acc,name)).fetchone():raise ValueError('该联系人已静默，请先在联系人表解除')
            c.execute("insert or ignore into w31_known(account,name,device) values(?,?,?)",(acc,name,i['device_id']))
            note='人工核实，允许以后的来信正常接待'
        else:
            note={'silent':'消息免打扰','blocked':'加入黑名单'}[action]
            if not c.execute("select 1 from contact_states where account_key=? and device_id=? and trim(contact)=?",(acc,i['device_id'],name)).fetchone():
                c.execute("""insert into contact_states(device_id,account_key,contact,stage,city,store_id,mode,sent_notes,closed_for_manual,
                    busy_reply_count,followup_sent_count,declined,last_error,updated_at,created_at,muted)
                    values(?,?,?,'greeting','','','未知','[]',0,0,0,0,'',current_timestamp,current_timestamp,0)""",(i['device_id'],acc,name))
            c.execute("""update contact_states set muted=1,muted_at=current_timestamp,muted_source='中控人工登记',muted_note=?
                where account_key=? and trim(contact)=?""",(note,acc,name))
            for r in c.execute("select id from contact_states where account_key=? and trim(contact)=?",(acc,name)).fetchall():
                c.execute("insert into hid_f18_mute_events(contact_id,muted,source,note,created_at) values(?,1,'中控人工登记',?,current_timestamp)",(r['id'],note))
        c.execute("insert into w31_log(device,event,detail) values(?,?,?)",(i['device_id'],action,'来信 #%d'%inbox))
    return note

def explain(cmd):
    """Three different failures that used to share one sentence."""
    if not cmd or cmd['status']=='done':return ''
    if cmd['status'] in ('queued','w30_hold','w31_hold','w36_hold'):return '排队中'
    if cmd['status']=='delivered':return '已领取，等待回执'
    if not cmd['delivery_count']:return '未领取，手机没有执行'
    if cmd['action']=='wechat' and any(x in str(cmd['detail'] or '') for x in ('未确认微信清空','不确定是否发送','无回执')):return UNKNOWN
    if cmd['status']=='failed' and cmd['detail'] not in ('','超时',None):return '设备明确报告失败'
    return '已领取，执行结果未知，不要重发'

def status(path):
    with closing(connect(path)) as c:
        rows=lambda s,*a:[dict(r) for r in c.execute(s,a).fetchall()]
        pages={r['device']:r for r in rows('select * from w31_page')}
        devices=[]
        for d in rows("""select id,name,enabled,control_mode,phone_last_seen,
              coalesce(phone_last_seen>=datetime('now','-45 seconds'),0) phone,coalesce(esp_last_seen>=datetime('now','-45 seconds'),0) board from devices"""):
            q=rows("""select (julianday('now')-julianday(min(created_at)))*86400 age,count(*) n from commands
                where device_id=? and target='phone' and status='queued' and coalesce(delivery_count,0)=0""",d['id'])[0]
            claim=rows("select id,delivered_at from commands where device_id=? and target='phone' and delivery_count>0 order by delivered_at desc limit 1",d['id'])
            page=pages.get(d['id']) or dict(state='none',reason='',since='')
            alert=''
            if d['phone'] and q['n'] and q['age']>20:alert='手机心跳正常，但有 %d 条指令超过 %d 秒没人领取%s'%(q['n'],q['age'],'' if q['age']>CLAIM_LIMIT else '。手机连续失败 3 次会自动冷却 1 到 3 分钟，请先等一下')
            elif page['state']=='stuck':alert=STUCK
            devices.append(dict(d,waiting=q['n'],last_claim=claim[0] if claim else None,page=page['state'],page_reason=page['reason'],page_since=page['since'],alert=alert))
        batches=[]
        for p in rows("select id,title,status,created_at from campaigns order by id desc limit 5"):
            each=[]
            for g in rows("select * from chat_groups where campaign_id=? order by id",p['id']):
                cmd=c.execute("""select * from commands where assignment_id=(select max(id) from assignments where chat_group_id=?)
                    and status<>'done' order by id desc limit 1""",(g['id'],)).fetchone()
                each.append(dict(device=g['device_id'],sent=g['total_sent'] or g['sent_count'] or 0,status=g['status'],error=g['last_error'] or '',
                    step=(json.loads(cmd['payload'] or '{}').get('operation') or cmd['action']) if cmd else '',command=cmd['id'] if cmd else None,why=explain(cmd) if g['status'] in ('failed','stopped') else ''))
            batches.append(dict(p,devices=each))
        friends=rows("""select w.assignment,w.device,w.state,a.last_error,a.created_at,
            (select detail from commands where assignment_id=w.assignment and json_extract(payload,'$.operation')='accept_friend' and status='done' order by id desc limit 1) accepted,
            (select status||':'||coalesce(delivery_count,0) from commands where assignment_id=w.assignment and json_extract(payload,'$.operation')='send_text' order by id desc limit 1) greeting,
            (select event from w31_log where assignment=w.assignment and event in ('home','stuck') order by id desc limit 1) home
            from w30_events w join assignments a on a.id=w.assignment where w.kind='friend' order by w.assignment desc limit 10""")
        for f in friends:
            f['accepted']='已通过' if f['accepted']=='已通过好友并核对会话' else '未确认'
            s,_,n=(f['greeting'] or '').partition(':')
            f['greeting']='手机已执行，未核对送达' if s=='done' and n!='0' else '未发送' if not s or n=='0' else '结果未知，不要重发'
            f['home']={'home':'已回首页','stuck':'未确认，已暂停'}.get(f['home'],'待核对')
        held=rows("""select i.id,i.device_id,i.contact,i.kind,i.created_at from hid_u2_review r join inbox_items i on i.id=r.inbox_id
            where r.reason=? and coalesce(r.decision,'')='' and i.status='manual'
            and not exists(select 1 from w31_known k where k.account=i.account_key and k.name=trim(i.contact)) order by i.id desc limit 30""",FIRST)
        notices=c.execute("select count(*) from w30_events where kind='notice'").fetchone()[0]
        mode=c.execute("select value from w31_config where key='first_contact'").fetchone()
        log=rows("select device,assignment,event,detail,at from w31_log where event<>'friend32' order by id desc limit 20")
        log+=rows("""select device,assignment,'friend32' event,inbox_id||':'||state detail,created at
                    from w30_events where kind='friend' order by inbox_id desc limit 100""")
        uncertain,busy,wait,follows=[],[],[],[]
        if c.execute("select 1 from sqlite_master where name='w35_uncertain'").fetchone():
            uncertain=rows("select device,name,cmd,at from w35_uncertain order by at desc")
            follows=rows("""select f.device,f.due,f.state,f.task,
                    (select detail from commands where device_id=f.device and action='wechat' and status='done'
                     and json_extract(payload,'$.operation')='scroll_home_top' order by id desc limit 1)='微信会话列表已回到顶部 W35' capable
                    from w35_follow f order by f.origin desc limit 20""")
            busy=rows("select device,batch,reason from w35_device order by device")
            wait=rows("select device,count(*) n from w35_wait group by device")
    return dict(follows=follows,uncertain=uncertain,busy=busy,wait=wait,version=VERSION,devices=devices,batches=batches,friends=friends,first=held,notices=notices,first_contact=mode[0] if mode else 'hold',log=log)

def routes(app,auth,path):
    from fastapi import HTTPException,Request
    @app.get('/api/admin/w31/status')
    def read(request:Request):
        auth(request);return status(path)
    @app.post('/api/admin/w35/checked/{cmd}')
    def checked(cmd:int,request:Request):
        auth(request)
        with closing(connect(path)) as c,c:
            rec=c.execute("delete from w35_uncertain where cmd=? returning device",(cmd,)).fetchone()
            if not rec:raise HTTPException(409,'此项已处理，请刷新')
            c.execute("insert into w31_log(device,event,detail) values(?,'cleared35',?)",(rec[0],'人工已核对指令 #'+str(cmd)+'，旧消息不补发'))
        return {'ok':True}
    @app.post('/api/admin/w31/page/{device}/recheck')
    def again(device:int,request:Request):
        auth(request)
        try:recheck(path,device)
        except ValueError as e:raise HTTPException(409,str(e))
        return {'ok':True}
    @app.post('/api/admin/w31/contact/{inbox}')
    def contact(inbox:int,body:dict,request:Request):
        auth(request)
        if body.get('action') not in ('allow','silent','blocked'):raise HTTPException(400,'操作无效')
        try:note=decide(path,inbox,body['action'])
        except ValueError as e:raise HTTPException(409,str(e))
        return {'ok':True,'note':note,'replayed':False}
    @app.post('/api/admin/w31/first-contact')
    def first(body:dict,request:Request):
        auth(request)
        if body.get('mode') not in ('hold','open'):raise HTTPException(400,'操作无效')
        with closing(connect(path)) as c,c:c.execute("insert or replace into w31_config values('first_contact',?)",(body['mode'],))
        return {'ok':True}
