"""W35. Contact gates and evidence. No code in this module sends a message."""
from contextlib import closing
from pathlib import Path
import sqlite3, json, time, threading, logging, re
import wechat_flow30 as flow

VERSION='20261227-W35'
log=logging.getLogger('wechat-addons')
BUSY="""exists(select 1 from chat_groups g join campaigns p on p.id=g.campaign_id
 where g.device_id={dev} and p.status='active' and g.status in ('pending','running'))"""
NOW="strftime('%Y-%m-%d %H:%M:%f','now')"
TERMINAL="""update w30_events set state='stopped' where kind='friend' and state in ('checking','ready')
 and assignment in (select id from assignments where status in ('failed','cancelled'))"""
# Match a list preview only to an adjacent, longer message from the same person.
PREVIEW="""length({short})>=13 and substr({short},-1)='…'
 and length({full})>=length({short}) and substr({full},1,length({short})-1)=substr({short},1,length({short})-1)
 and substr({full},-1)<>'…'"""
def rules():
    same="""i.device_id=new.device_id and i.account_key=new.account_key and trim(i.contact)=trim(new.contact)
      and i.kind='text' and i.id<new.id and i.status='queued' and i.event_id<>new.event_id
      and (julianday(new.created_at)-julianday(i.created_at))*86400 between 0 and 2
      and not exists(select 1 from assignments where inbox_id=i.id)"""
    return {
    'w35_return_join':f"""after update of status on commands when new.assignment_id is null and new.action='wechat'
       and new.status in ('done','failed','cancelled') and new.status<>old.status and new.delivery_count>0
       and json_extract(new.payload,'$.operation')='join_group_card'
       begin
         insert into w31_page(device,state,since,reason,tries,next_at)
           values(new.device_id,'unconfirmed',{NOW},'进群任务结束，复核微信首页',0,'')
           on conflict(device) do update set state='unconfirmed',since=excluded.since,reason=excluded.reason,
             assignment=null,check_cmd=null,tries=0,next_at='' where w31_page.state<>'stuck';
       end""",
    'w35_follow_stop':"""after update of muted,closed_for_manual,declined,stage on contact_states
       when new.muted=1 or new.closed_for_manual=1 or new.declined=1 or new.stage not in ('mode_ask','city_note','material_request','salary_reply')
       begin
         update w35_follow set state='cancelled' where account=new.account_key and name=new.contact and state in ('waiting','scheduled');
         update commands set status='cancelled',detail='静默、人工或阶段变化，取消跟进' where status in ('queued','w31_hold') and
           assignment_id in (select task from w35_follow where account=new.account_key and name=new.contact and state='cancelled');
         update assignments set status='cancelled',stop_repeat=1,last_error='接待条件变化，取消跟进' where status in ('running','scheduled','held','pending') and
           id in (select task from w35_follow where account=new.account_key and name=new.contact and state='cancelled');
       end""",
    'w35_record_reply':"""after update of status on assignments when new.status='success' and old.status<>'success'
       and new.inbox_id is not null and exists(select 1 from tasks where id=new.task_id and type='private')
       begin
         insert or ignore into w35_follow(origin,inbox,device,account,name,cmd,due,state)
         select new.id,i.id,i.device_id,i.account_key,trim(i.contact),q.id,datetime('now','+24 hours'),'waiting'
           from inbox_items i join commands q on q.assignment_id=new.id
           join contact_states s on s.device_id=i.device_id and s.account_key=i.account_key and s.contact=trim(i.contact)
           where i.id=new.inbox_id and i.device_id=new.device_id and i.kind='text' and length(i.event_id)>0
             and q.action='wechat' and q.status='done' and q.delivery_count=1 and json_valid(q.payload)
             and json_extract(q.payload,'$.operation')='send_text' and length(trim(json_extract(q.payload,'$.text')))>0
             and s.stage in ('city_note','mode_ask','salary_reply','material_request') and s.followup_sent_count=0
             and not exists(select 1 from w36_mode m where m.device=i.device_id and m.account=i.account_key and m.name=trim(i.contact) and m.mode<>'recruit')
             and s.muted=0 and s.closed_for_manual=0 and s.declined=0
             and not exists(select 1 from inbox_items j where j.account_key=i.account_key and trim(j.contact)=trim(i.contact) and j.id>i.id and j.status<>'echo')
             and exists(select 1 from settings where key='recruiting' and json_extract(value,'$.enabled')=1 and json_extract(value,'$.followup_enabled')=1)
             order by q.id desc limit 1;
       end""",
    'w35_new_turn':"""after insert on inbox_items when new.status<>'echo' and exists(
         select 1 from w35_follow where account=new.account_key and name=trim(new.contact) and state in ('waiting','scheduled'))
       begin
         update w35_follow set state='cancelled' where account=new.account_key and name=trim(new.contact) and state in ('waiting','scheduled');
         update commands set status='cancelled',detail='收到新消息，取消跟进' where status in ('queued','w31_hold')
           and assignment_id in (select task from w35_follow where account=new.account_key and name=trim(new.contact) and state='cancelled');
         update assignments set status='cancelled',stop_repeat=1,last_error='已有新来信，取消跟进' where status in ('running','pending','held','scheduled')
           and id in (select task from w35_follow where account=new.account_key and name=trim(new.contact) and state='cancelled');
       end""",
    'w35_follow_guard':"""after insert on commands when new.assignment_id is not null and exists(
        select 1 from w35_follow f where f.task=new.assignment_id and
        (f.state<>'scheduled' or time('now','localtime') not between '10:00:00' and '19:59:59'
         or not exists(select 1 from w35_eligible v where v.origin=f.origin)
         or exists(select 1 from commands z where z.assignment_id=f.task and z.step_index=new.step_index and z.id<>new.id)))
       begin
         update commands set status='cancelled',detail='跟进条件已变或重复步骤' where id=new.id;
         update assignments set status='cancelled',last_error='跟进条件已变，停止',stop_repeat=1 where id=new.assignment_id;
       end""",
    'w35_follow_result':"""after update of status on assignments when new.status in ('failed','success','cancelled')
       and exists(select 1 from w35_follow where task=new.id)
       begin
         update w35_follow set state=case when new.status='success' and exists(select 1 from commands where assignment_id=new.id
           and status='done' and delivery_count=1 and json_extract(payload,'$.operation')='send_text')
           then 'executed' else 'stopped' end where task=new.id and state='scheduled';
         update contact_states set followup_sent_count=1 where exists(select 1 from w35_follow f where f.task=new.id and f.state='executed'
           and f.account=contact_states.account_key and f.name=contact_states.contact and f.device=contact_states.device_id);
       end""",
    'w35_finish':"""after update of status on assignments when new.status in ('failed','cancelled','success')
        and exists(select 1 from w30_events where assignment=new.id and kind='friend')
        begin
        update w30_events set state=case when new.status='success'
           and exists(select 1 from commands where assignment_id=new.id and status='done' and detail='已通过好友并核对会话'
              and json_extract(payload,'$.operation')='accept_friend')
           and exists(select 1 from commands where assignment_id=new.id and status='done' and delivery_count>0
              and json_extract(payload,'$.operation')='send_text') then 'executed' else 'stopped' end
           where assignment=new.id and kind='friend' and state in ('checking','ready');
        end""",
    'w35_preview':f"""after insert on inbox_items when new.kind='text' and new.status='queued'
       and trim(coalesce(new.contact,''))<>'' and trim(coalesce(new.event_id,''))<>''
       and exists(select 1 from w30_live where id=new.device_id and account_key=new.account_key)
       begin
       insert or ignore into w35_preview(short_id,full_id)
        select case when substr(new.text,-1)='…' then new.id else i.id end,
               case when substr(new.text,-1)='…' then i.id else new.id end
        from inbox_items i where {same} and
          (({PREVIEW.format(short="i.text",full="new.text")}) or ({PREVIEW.format(short="new.text",full="i.text")}))
        order by i.id desc limit 1;
       update inbox_items set status='skipped' where status='queued' and id in
         (select short_id from w35_preview where short_id=new.id or full_id=new.id);
       end""",
    'w35_defer':f"""after insert on inbox_items when new.status='queued' and new.kind in ('text','note','image')
       and exists(select 1 from w30_live where id=new.device_id and account_key=new.account_key)
       and not exists(select 1 from w30_silent where account_key=new.account_key and name=trim(new.contact))
       and not exists(select 1 from w36_mode where device=new.device_id and account=new.account_key and name=trim(new.contact) and mode<>'recruit')
       and ({BUSY.format(dev="new.device_id")} or exists(select 1 from w35_due where device=new.device_id and until_at>current_timestamp))
       begin
       insert or ignore into w35_wait(inbox,device,account,arrival)
        select new.id,new.device_id,new.account_key,{NOW} where exists(select 1 from inbox_items where id=new.id and status='queued');
       update inbox_items set status='manual' where id=new.id and status='queued';
       end""",
    'w35_hold_contact':"""after insert on inbox_items when new.kind in ('text','note','image') and new.status='queued'
       and exists(select 1 from w35_uncertain u where u.device=new.device_id and u.account=new.account_key and u.name=trim(new.contact))
       begin
        insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
          values(new.id,'上次发送结果未知，请先人工核对',new.status);
        update inbox_items set status='manual' where id=new.id and status='queued';
       end""",
    'w35_ambiguous':"""after update of status on commands when new.action='wechat'
       and new.status in ('failed','cancelled') and coalesce(new.delivery_count,0)>0
       and json_valid(new.payload) and json_extract(new.payload,'$.operation') in ('send_text','send_note')
       and old.status not in ('failed','done','cancelled')
       begin
        insert or ignore into w35_uncertain(device,account,name,cmd,at)
        select new.device_id,coalesce(i.account_key,w.account),trim(coalesce(i.contact,w.name)),new.id,current_timestamp
        from assignments a left join inbox_items i on i.id=a.inbox_id
        left join w30_events w on w.assignment=a.id and w.kind='friend'
        where a.id=new.assignment_id and a.device_id=new.device_id and length(trim(coalesce(i.contact,w.name)))>0;
        insert or ignore into w35_uncertain(device,account,name,cmd,at)
        select device,account,name,new.id,current_timestamp from w35_follow where task=new.assignment_id;
        insert into w31_log(device,assignment,event,detail) select new.device_id,new.assignment_id,'unknown35',
          '发送结果不明，请核对指令 #'||new.id||'，禁止重发' where exists(select 1 from w35_uncertain where cmd=new.id);
       end""",
    'w35_prevent':"""after insert on commands when new.status='queued' and new.assignment_id is not null
       and exists(select 1 from assignments a left join inbox_items i on i.id=a.inbox_id
         left join w30_events w on w.assignment=a.id and w.kind='friend'
         join w35_uncertain u on u.device=a.device_id and u.account=coalesce(i.account_key,w.account)
           and u.name=trim(coalesce(i.contact,w.name)) where a.id=new.assignment_id)
       begin
        update commands set status='cancelled',detail='上次发送未核实，已拦截' where id=new.id;
        update assignments set status='cancelled',stop_repeat=1,last_error='上次发送未核实，请转人工' where id=new.assignment_id;
       end""",
    'w35_batch_start':f"""after update of status on chat_groups when new.status='running' and old.status<>'running'
      begin delete from w35_due where device=new.device_id; end""",
    'w35_batch_exception':"""after update of status on chat_groups when new.status='failed' and old.status<>'failed'
       begin
        insert or replace into w35_device(device,batch,reason) values(new.device_id,new.campaign_id,coalesce(nullif(new.last_error,''),'群发未完成，请核对进度'));
        update devices set control_mode='manual' where id=new.device_id and control_mode='auto';
        insert into w31_log(device,event,detail) values(new.device_id,'batch35','群发异常，本机转人工，不补发。批次 #'||new.campaign_id);
       end""",
    'w35_recover':"""after update of control_mode on devices when old.control_mode='manual' and new.control_mode='auto'
       begin delete from w35_device where device=new.id; end""",
    }

def deploy(path):
    with closing(flow.connect(path)) as c,c:
        c.execute('begin immediate')
        for sql in (
            """create table if not exists w35_follow(origin integer primary key,inbox integer unique,device integer,
             account text,name text,cmd integer unique,due text,state text,task integer unique)""",
            "create index if not exists w35_follow_state on w35_follow(state,due)",
            "drop view if exists w35_eligible",
            """create view w35_eligible as select f.*,s.stage from w35_follow f
               join w30_live l on l.id=f.device and l.account_key=f.account
               join contact_states s on s.device_id=f.device and s.account_key=f.account and s.contact=f.name
               join settings r on r.key='recruiting' and json_extract(r.value,'$.enabled')=1 and json_extract(r.value,'$.followup_enabled')=1
               join assignments a on a.id=f.origin join tasks t on t.id=a.task_id and t.type='private' and t.status='active'
               where s.stage in ('city_note','mode_ask','salary_reply','material_request') and s.muted=0 and s.closed_for_manual=0
               and s.declined=0 and s.followup_sent_count=0 and f.due<=current_timestamp and f.due>datetime('now','-24 hours')
               and not exists(select 1 from inbox_items j where j.account_key=f.account and trim(j.contact)=f.name and j.id>f.inbox and j.status<>'echo')
               and not exists(select 1 from w36_mode m where m.account=f.account and m.name=f.name and m.device=f.device and m.mode<>'recruit')
               and not exists(select 1 from w35_uncertain u where u.account=f.account and u.name=f.name)
               and not exists(select 1 from w35_due b where b.device=f.device and b.until_at>current_timestamp)
               and not exists(select 1 from chat_groups g join campaigns p on p.id=g.campaign_id where g.device_id=f.device and p.status='active' and g.status in ('pending','running'))""",
            "create table if not exists w36_mode(device integer,account text,name text,mode text,changed text default current_timestamp,primary key(device,account,name))",
            "create table if not exists w35_preview(short_id integer primary key,full_id integer unique)",
            "create table if not exists w35_device(device integer primary key,batch integer,reason text)",
            "create table if not exists w35_due(device integer primary key,until_at text)",
            "create table if not exists w35_wait(inbox integer primary key,device integer,account text,arrival text)",
            "create table if not exists w35_uncertain(device integer,account text,name text,cmd integer unique,at text,primary key(device,account,name))",
            "create table if not exists w35_home(cmd integer primary key,device integer unique,account text,prior text,until_at text,issued text)",
        ):c.execute(sql)
        for name,body in rules().items():
            c.execute('drop trigger if exists '+name)
            c.execute('create trigger '+name+' '+body)
        home_trigger(c)
        c.execute("""update settings set value=json_set(value,'$.followup_city_hours',24,'$.followup_salary_hours',24,
                '$.followup_work_start','10:00','$.followup_work_end','20:00') where key='recruiting' and json_valid(value)
                and not exists(select 1 from w31_config where key='w35_timing')""")
        c.execute("insert or ignore into w31_config(key,value) values('w35_timing','1')")
        c.execute(TERMINAL)
        c.execute("delete from w35_due where until_at<=current_timestamp")
        c.execute("delete from w35_wait where inbox not in(select id from inbox_items where status='manual')")

def release(path,active):
    with closing(flow.connect(path)) as c,c:
        c.execute('begin immediate')
        c.execute("delete from w35_due where until_at<=current_timestamp")
        c.execute("delete from w35_wait where inbox not in(select id from inbox_items where status='manual')")
        for row in c.execute("""select q.*,i.contact,i.event_id,i.created_at from w35_wait q join inbox_items i on i.id=q.inbox
               where i.device_id=q.device and i.account_key=q.account order by q.inbox""").fetchall():
            key,dev,acc=row['inbox'],row['device'],row['account']
            if c.execute('select 1 from w30_blocked where id=?',(key,)).fetchone():
                c.execute("update inbox_items set status='skipped' where id=? and status='manual'",(key,))
            elif not active or not c.execute("select 1 from w30_live where id=? and account_key=?",(dev,acc)).fetchone():
                c.execute("insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(?,'群发期间人工接管或账号变化，不补发','manual')",(key,))
            elif c.execute("select 1 where "+BUSY.format(dev="?")+" or exists(select 1 from w35_due where device=?)",(dev,dev)).fetchone():
                continue
            elif (not flow.valid(row['contact']) or not row['event_id'] or
                  c.execute("""select 1 from hid_u2_review where inbox_id=? union all
                     select 1 from assignments where inbox_id=? union all
                     select 1 from contact_states where account_key=? and trim(contact)=trim(?) and (muted=1 or closed_for_manual=1 or declined=1) union all
                     select 1 from w35_uncertain where account=? and name=trim(?)""",
                     (key,key,acc,row['contact'],acc,row['contact'])).fetchone()):
                c.execute("insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(?,'群发后身份或状态待核对','manual')",(key,))
            elif not c.execute("select 1 from w31_page where device=? and state='home' and julianday(since)>=julianday(?)",(dev,row['arrival'])).fetchone():
                # A scheduled operation may have ended without the main app issuing a page check.
                c.execute("""update w31_page set state='unconfirmed',reason='群发后复核微信首页',check_cmd=null,tries=0,next_at='',since=current_timestamp
                       where device=? and state='home'""",(dev,))
                c.execute("""insert or ignore into w31_page(device,state,since,reason) values(?,'unconfirmed',current_timestamp,'群发后复核微信首页')""",(dev,))
                continue
            else:
                c.execute("update inbox_items set status='queued' where id=? and status='manual'",(key,))
            c.execute("delete from w35_wait where inbox=?",(key,))

def home_trigger(c):
    # A 1.6.7 acknowledgement can also mean "Me", not the conversation list.
    c.execute("drop trigger if exists w31_home")
    c.execute(f"""create trigger w31_home after update of status on commands
    when new.action='wechat' and new.status='done' and old.status<>'done'
     and new.detail in ('微信会话列表已回到顶部','微信会话列表已回到顶部 W35') and json_valid(new.payload)
     and json_extract(new.payload,'$.operation')='scroll_home_top'
     and exists(select 1 from w31_page p where p.device=new.device_id and p.state='unconfirmed'
       and p.check_cmd=new.id and julianday(p.since)<=julianday(new.created_at))
    begin
      insert or ignore into w35_home(cmd,device,account,prior,until_at,issued)
       select new.id,id,account_key,view_until,strftime('%Y-%m-%d %H:%M:%f','now','+16 seconds')||'000',{NOW}
       from w30_live join devices using(id,account_key) where id=new.device_id
        and account_key=json_extract(new.payload,'$.account_key');
      update devices set view_until=(select until_at from w35_home where cmd=new.id)
       where id=new.device_id and coalesce(julianday(view_until),0)<(select julianday(until_at) from w35_home where cmd=new.id);
    end""")

def home_frame(raw):
    import io
    from PIL import Image
    pic=Image.open(io.BytesIO(raw)).convert('RGB')
    w,h=pic.size
    if w>=h or w<300:return False
    # Green must belong to the first tab, not Contacts, Discover or Me.
    def active(left,right):
        data=pic.crop((int(w*left),int(h*.913),int(w*right),int(h*.988)))
        return sum(1 for r,g,b in data.getdata() if g>125 and g-r>55 and g-b>30)>data.width*data.height*.005
    if not active(.05,.20) or any(active(a,b) for a,b in ((.29,.46),(.55,.70),(.80,.95))):return False
    rows=flow.scan(raw)
    tabs={x['text'].strip() for x in rows if x['cy']>.9}
    if not {'微信','通讯录'}<=tabs or '发现' not in tabs:return False
    title=[x['text'].strip() for x in rows if .28<x['cx']<.72 and .04<x['cy']<.108]
    if title and not any(re.fullmatch(r'微信(?:[（(]\d+\+?[）)])?',z) for z in title):return False
    return bool(title) or any(x['cx']>.75 and .105<x['cy']<.88 and re.search(r'\d{1,2}[:：]\d{2}|昨天|星期|周[一二三四五六日]',x['text']) for x in rows)

def check_home(path,active):
    import datetime,subprocess
    with closing(flow.connect(path)) as c:
        checks=c.execute('select * from w35_home').fetchall()
    for rec in checks:
        i,cmd=rec['device'],rec['cmd']
        file=Path(path).parent/'live'/f'{i}.jpg'
        ts=datetime.datetime.fromisoformat(rec['issued']+'+00:00').timestamp()
        match=False
        try:
            if active and .2<=time.time()-ts<16 and file.is_file():
                stat=file.stat()
                if ts+.15<stat.st_mtime<=time.time() and time.time()-stat.st_mtime<5 and 0<stat.st_size<12000000:
                    match=home_frame(file.read_bytes())
                    if time.time()-stat.st_mtime>6:match=False
        except (ValueError,OSError,subprocess.TimeoutExpired,KeyError):
            pass
        with closing(flow.connect(path)) as c,c:
            c.execute("begin immediate")
            page=c.execute("""select p.assignment from w31_page p join w35_home v on v.cmd=p.check_cmd and p.device=v.device
              join w30_live d on d.id=v.device and d.account_key=v.account where v.cmd=? and p.state='unconfirmed'""",(cmd,)).fetchone()
            if page and active and not match and time.time()-ts<16:continue
            if match and page and active and time.time()-ts<16:
                c.execute(f"""update w31_page set state='home',since={NOW},reason='手机回执及微信会话列表画面一致',
                     check_cmd=null,tries=0,next_at='' where device=? and check_cmd=?""",(i,cmd))
                c.execute("insert into w31_log(device,assignment,event,detail) values(?,?,'home','回执及会话列表画面一致')",(i,page[0]))
            elif page and active:
                import wechat_w31 as guard
                guard.stuck(c,dict(device=i,assignment=page[0]),'手机返回成功，但未能核实微信会话列表。请人工检查')
            c.execute("update devices set view_until=? where id=? and view_until=?",(rec['prior'],i,rec['until_at']))
            c.execute('delete from w35_home where cmd=?',(cmd,))

def stop_device(path,dev,reason):
    with closing(flow.connect(path)) as c,c:
        c.execute("begin immediate")
        c.execute("insert or replace into w35_device values(?,null,?)",(dev,reason))
        c.execute("update devices set control_mode='manual' where id=? and control_mode='auto'",(dev,))
        c.execute("delete from w35_due where device=?",(dev,))
        c.execute("insert into w31_log(device,event,detail) values(?,'batch35',?)",(dev,reason))

def priority(path,ids):
    with closing(flow.connect(path)) as c,c:
        c.executemany("insert or replace into w35_due values(?,datetime('now','+45 seconds'))",[(i,) for i in ids])

def ready_page(path,dev):
    with closing(flow.connect(path)) as c:
        return not c.execute("""select 1 from w31_page where device=? and state<>'home'
        union all select 1 from w35_due where device=? and until_at>current_timestamp""",(dev,dev)).fetchone()


def follow(path,active,ready):
    # No synthetic messages or historical backfill. The phone must verify the last outbound bubble.
    with closing(flow.connect(path)) as c,c:
        row=c.execute("select origin from w35_follow where state='waiting' and due<=current_timestamp limit 1").fetchone()
        if not row:return
        if not active:
            c.execute("update w35_follow set state='paused' where state='waiting' and due<=current_timestamp")
            return
        if not 10<=time.localtime().tm_hour<20:return
        c.execute("update w35_follow set state='expired' where state='waiting' and due<=datetime('now','-24 hours')")
        c.commit()
        ids=c.execute("select distinct device from w35_eligible where state='waiting'").fetchall()
        for (dev,) in ids:
            if not ready(dev)[0]:continue
            c.execute('begin immediate')
            rec=c.execute("""select f.*,a.task_id,json_extract(q.payload,'$.text') prior,i.event_id
               from w35_eligible f join assignments a on a.id=f.origin join commands q on q.id=f.cmd
               join inbox_items i on i.id=f.inbox join w31_page p on p.device=f.device and p.state='home'
               where f.state='waiting' and f.device=?
                 and (select detail from commands where device_id=f.device and action='wechat' and status='done' and
                   json_extract(payload,'$.operation')='scroll_home_top' order by id desc limit 1)='微信会话列表已回到顶部 W35'
                 and not exists(select 1 from assignments where device_id=f.device and status in ('scheduled','running','held','pending'))
                 and not exists(select 1 from commands where device_id=f.device and status in ('queued','delivered','w31_hold','w30_hold'))
                 and not exists(select 1 from inbox_items where device_id=f.device and status in ('queued','doing'))
               order by due limit 1""",(dev,)).fetchone()
            if not rec:
                c.rollback();continue
            cfg=json.loads(c.execute("select value from settings where key='recruiting'").fetchone()[0])
            key='followup_city_text' if rec['stage'] in ('city_note','mode_ask') else 'followup_salary_text'
            text=(cfg.get(key) or '').strip()
            if not text or not flow.valid(rec['name']) or text==rec['prior']:
                c.execute("update w35_follow set state='skipped' where origin=?",(rec['origin'],));c.commit();continue
            plan=json.dumps([dict(op='wechat',operation='open_inbox',event_id='w35-follow:'+rec['event_id'],contact=rec['name'],text=rec['prior']),
                dict(op='wechat',operation='prepare'),dict(op='deliver_text',text=text,source='定时跟进'),
                dict(op='wechat',operation='restore_focus'),dict(op='hid_paste',send_enter=False),
                dict(op='wechat',operation='send_text',text=text,return_home=True)],ensure_ascii=False)
            aid=c.execute("""insert into assignments(task_id,device_id,status,attempt,plan_template,plan_json,plan_index,ai_state,
                next_run_at,last_error,selected_text,rounds,stop_repeat,updated_at,created_at)
                values(?,?,'scheduled',0,?,?,0,'',current_timestamp,'',?,0,1,current_timestamp,current_timestamp)""",
                (rec['task_id'],dev,plan,plan,text)).lastrowid
            c.execute("update w35_follow set state='scheduled',task=? where origin=? and state='waiting'",(aid,rec['origin']))
            c.commit()


def monitor_batches(path):
    # One handset can lose its heartbeat during a directory round. Do not retry its current row.
    with closing(flow.connect(path)) as c,c:
        if not c.execute("select 1 from campaigns where status='active' and send_mode='directory'").fetchone():return
        c.execute("begin immediate")
        affected=c.execute("""select g.id,g.campaign_id,g.device_id from chat_groups g
              join campaigns p on p.id=g.campaign_id join devices d on d.id=g.device_id
              where g.status in ('pending','running') and p.status='active' and p.send_mode='directory'
              and (d.control_mode='manual' or d.enabled=0 or coalesce(d.phone_last_seen,'')<datetime('now','-45 seconds')
                   or coalesce(d.esp_last_seen,'')<datetime('now','-45 seconds'))""").fetchall()
        for gid,batch,dev in affected:
            why='手机或板子失联、停用或已接管，核对本机最后一群，不自动补发'
            c.execute("""update commands set status='cancelled',detail=?,finished_at=current_timestamp where device_id=?
                and status in ('queued','delivered') and assignment_id in (select id from assignments where chat_group_id=?)""",(why,dev,gid))
            c.execute("""update assignments set status='failed',stop_repeat=1,last_error=?,updated_at=current_timestamp
                where device_id=? and chat_group_id=? and status in ('held','pending','running','scheduled')""",(why,dev,gid))
            c.execute("update chat_groups set status='failed',last_error=?,updated_at=current_timestamp where id=?",(why,gid))
            c.execute("""update campaigns set status='failed' where id=? and status='active' and not exists(
                select 1 from chat_groups where campaign_id=? and status in ('pending','running','waiting'))""",(batch,batch))
