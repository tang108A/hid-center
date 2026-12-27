"""Local inbox guards. All SQL below runs inside the caller's transaction."""
import sqlite3

def release_stale(db):
    # Never cancel a command that may have sent anything. Only failed foreground opens.
    stuck=db.execute("""
      select a.id,i.id from assignments a join inbox_items i on i.id=a.inbox_id and i.device_id=a.device_id
      where a.status='scheduled' and i.status='doing' and a.attempt>=2
        and julianday(a.next_run_at)<julianday('now','-10 minutes')
        and a.last_error like '%微信未处于前台%'
        and exists(select 1 from commands where assignment_id=a.id)
        and not exists(select 1 from commands where assignment_id=a.id and
          (coalesce(status,'')!='failed' or coalesce(action,'')!='wechat' or
           coalesce(case when json_valid(payload) then json_extract(payload,'$.operation') end,'')!='open_inbox'))
        and not exists(select 1 from commands where device_id=a.device_id and status in ('queued','delivered'))
        and not exists(select 1 from assignments b where b.inbox_id=i.id and b.id<>a.id)""").fetchall()
    for aid,iid in stuck:
        reason=f'分派 #{aid} 多次未打开微信且重试超时，未发送，请人工核对'
        db.execute("update assignments set status='cancelled',last_error=?,updated_at=CURRENT_TIMESTAMP where id=? and status='scheduled'",(reason,aid))
        db.execute("update inbox_items set status='manual' where id=? and status='doing'",(iid,))
        db.execute("insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(?,?,'doing')",(iid,reason))
    return len(stuck)

def install(db):
    stmts=[
    """create table if not exists hid_u3_dialogue(
        inbox_id integer primary key,original_id integer,account_key text,role text,text text,
        task_id integer,device_id integer,created_at text,contact text,source text,archived text default current_timestamp)""",
    """create table if not exists hid_u3_repeats(
        inbox_id integer primary key,first_id integer not null,reason text not null,
        detected text default current_timestamp)""",
    """create index if not exists hid_u3_party on inbox_items(device_id,account_key,contact,id)""",
    """create index if not exists hid_u3_event on inbox_items(device_id,event_id)""",
    "drop trigger if exists hid_u2_incoming",
    """create trigger hid_u2_incoming after insert on inbox_items
    when new.kind in ('text','note','image') and new.status in ('manual','queued')
    begin
      insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
       select new.id,'联系人不明确或疑似姓名与正文对调，禁止自动回复',new.status
       where length(trim(coalesce(new.contact,'')))=0 or trim(new.contact) in ('微信','WeChat','未知联系人')
       or (new.kind='text' and trim(new.contact)<>trim(new.text)
         and not exists(select 1 from contact_states where device_id=new.device_id and account_key is new.account_key and contact=trim(new.contact))
         and (exists(select 1 from contact_states where device_id=new.device_id and account_key is new.account_key and contact=trim(new.text))
          or instr(new.contact,'？') or instr(new.contact,'?') or instr(new.contact,'，') or instr(new.contact,char(10)) or length(new.contact)>18));
      insert or ignore into hid_u3_repeats(inbox_id,first_id,reason)
       select new.id,coalesce(r.first_id,p.id),'同账号、同联系人短时间内重复来信，保留原件待人工核对'
       from inbox_items p left join hid_u3_repeats r on r.inbox_id=p.id
       where new.kind='text' and length(trim(new.text))>0 and length(trim(new.contact))>0
       and p.id=(select id from inbox_items where device_id=new.device_id and account_key is new.account_key
          and contact=new.contact and id<new.id and kind in ('text','image','note') order by id desc limit 1)
       and p.kind='text' and p.status not in ('echo','skipped') and trim(p.text)=trim(new.text)
       and (julianday(new.created_at)-julianday(p.created_at))*86400 between 0 and 135
       and not exists(select 1 from dialogue d where d.device_id=new.device_id and d.account_key is new.account_key
          and d.contact=new.contact and d.role='out' and d.created_at>=p.created_at and d.created_at<=new.created_at);
      insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
       select new.id,reason,new.status from hid_u3_repeats where inbox_id=new.id;
      insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
       select new.id,'接管或跨平台来信',new.status where new.status='queued' and
        ((select control_mode from devices where id=new.device_id)='manual' or
         coalesce((select case when json_valid(value) then json_extract(value,'$.active_platform') end from settings where key='platform_gate'),'paused')<>'wechat');
      update inbox_items set status='manual' where id=new.id and exists(select 1 from hid_u2_review where inbox_id=new.id);
    end""",
    "drop trigger if exists hid_u3_requeue",
    """create trigger hid_u3_requeue after update of status on inbox_items
       when new.status='queued' and exists(select 1 from hid_u2_review where inbox_id=new.id)
       begin update inbox_items set status='manual' where id=new.id; end"""]
    for sql in stmts:db.execute(sql)

def group_history(db):
    # Group runs of at least four, only when the same dialogue has no intervening response.
    rows=db.execute("""select i.id,i.device_id,i.account_key,i.contact,i.kind,i.text,i.status,
      julianday(i.created_at)*86400, i.created_at,coalesce(r.decision,'')
      from inbox_items i left join hid_u2_review r on r.inbox_id=i.id
      where i.kind in ('text','image','note') order by i.id""").fetchall()
    groups=[];last={}
    for row in rows:
        iid,d,a,name,k,txt,status,stamp,created,decision=row
        party=(d,a,name)
        prev=last.get(party)
        if not name or not txt or not stamp or status!='manual' or k!='text':
            last.pop(party,None)
            continue
        if (not prev or txt!=prev[-1][5] or not 0<=stamp-prev[-1][7]<=135
           or db.execute("""select 1 from dialogue where device_id=? and account_key is ? and contact=?
                   and role='out' and created_at between ? and ?""",(d,a,name,prev[-1][8],created)).fetchone()):
            prev=[];groups.append(prev)
        prev.append(row);last[party]=prev
    for group in groups:
        if len(group)<4:continue
        for row in group[1:]:
            if row[-1]:continue
            db.execute("insert or ignore into hid_u3_repeats(inbox_id,first_id,reason) values(?,?,'历史连续同文，疑似重放，保留原件')",(row[0],group[0][0]))
            db.execute("insert or ignore into hid_u2_review(inbox_id,reason,prior_status) values(?,'历史连续同文','manual')",(row[0],))

def archive_replay(db):
    # The phone can assign a fresh UUID to the same notification every minute.
    # Only move the matching dialogue when both sides are unique. Inbox originals stay intact.
    pairs=db.execute("""select i.id,d.id from hid_u3_repeats p join inbox_items i on i.id=p.inbox_id
        join dialogue d on i.device_id=d.device_id and i.account_key is d.account_key and i.contact=d.contact
          and i.text=d.text and d.role='in' and abs(julianday(i.created_at)-julianday(d.created_at))<0.4/86400
        where i.status='manual' and not exists(select 1 from hid_u3_dialogue where inbox_id=i.id)
          and not exists(select 1 from inbox_items j where j.id<>i.id and j.device_id=i.device_id
          and j.account_key is i.account_key and j.contact=i.contact and j.text=i.text
          and abs(julianday(j.created_at)-julianday(d.created_at))<0.4/86400)
        group by i.id having count(*)=1""").fetchall()
    for iid,did in pairs:
        row=db.execute("""insert into hid_u3_dialogue(inbox_id,original_id,account_key,role,text,task_id,device_id,created_at,contact,source)
            select ?,id,account_key,role,text,task_id,device_id,created_at,contact,source from dialogue where id=? and role='in'""",(iid,did))
        if row.rowcount==1:db.execute("delete from dialogue where id=? and role='in'",(did,))
    return len(pairs)

def restore_replay(db,iid):
    db.execute("""insert into dialogue(id,account_key,role,text,task_id,device_id,created_at,contact,source)
        select case when not exists(select 1 from dialogue where id=d.original_id) then original_id end,
        account_key,role,text,task_id,device_id,created_at,contact,source from hid_u3_dialogue d where inbox_id=?""",(iid,))
    db.execute("delete from hid_u3_dialogue where inbox_id=?",(iid,))
