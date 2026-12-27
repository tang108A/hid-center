"""W32 contact reception. Install transactionally without resetting the running scheduler.
No polling endpoints, new outbound jobs or replay of inbox entries.
"""
import sqlite3
from contextlib import closing

VERSION = '20261227-W32'
# SQLite compares the view lease with SQLAlchemy's UTC time. Restore only our lease.
LEASE = "strftime('%Y-%m-%d %H:%M:%f','now','+24 seconds')||'000'"

def install(c):
    c.execute("""create table if not exists w32_frames(command integer primary key,device integer unique,
                 prior text,until_at text not null)""")
    c.execute("""create table if not exists w32_answers(assignment integer primary key, reply text not null)""")
    for name,sql in triggers().items():
        c.execute('drop trigger if exists '+name)
        c.execute('create trigger '+name+' '+sql)
    # Link historical outcomes for display only. Do not change any event, inbox or command.
    if not c.execute("select 1 from w31_log where event='friend32'").fetchone():
        c.execute("""insert into w31_log(device,assignment,event,detail,at)
        select device,assignment,'friend32',inbox_id||':'||state,created from
        (select * from w30_events where kind='friend' order by inbox_id desc limit 8)
        order by inbox_id""")

def deploy(path):
    with closing(sqlite3.connect(path,timeout=8)) as c,c:
        c.execute('begin immediate')
        install(c)

def rollback(c):
    for name in triggers():c.execute('drop trigger if exists '+name)
    c.execute("""update devices set view_until=(select prior from w32_frames where device=devices.id)
        where exists(select 1 from w32_frames where device=devices.id and until_at=devices.view_until)""")
    c.execute('drop table if exists w32_frames')
    c.execute('drop table if exists w32_answers')
    c.execute("delete from w31_log where event in ('friend32','answer32')")

def triggers():
    return {
    'w32_frame_begin':f"""after update of status on commands
      when new.status='w30_hold' and old.status='queued' and new.action='wechat'
        and json_extract(new.payload,'$.operation')='prepare'
        and exists(select 1 from w30_events w join w30_live l on w.device=l.id and w.account=l.account_key
            join assignments a on a.id=w.assignment and a.device_id=l.id
            where w.assignment=new.assignment_id and w.kind='friend' and w.device=new.device_id
            and w.state='checking' and a.status='running'
            and not exists(select 1 from w30_silent s where s.account_key=w.account and s.name=w.name))
        and exists(select 1 from commands p where p.assignment_id=new.assignment_id and p.device_id=new.device_id
            and json_extract(p.payload,'$.operation')='accept_friend'
            and p.status='done' and p.detail='已通过好友并核对会话')
      begin
        delete from w32_frames where device=new.device_id and julianday(until_at)<=julianday('now');
        insert or ignore into w32_frames(command,device,prior,until_at)
          select new.id,id,view_until,{LEASE} from devices where id=new.device_id
          and coalesce(julianday(view_until),0)<julianday({LEASE});
        update devices set view_until=(select until_at from w32_frames where command=new.id)
          where id=new.device_id and exists(select 1 from w32_frames where command=new.id);
      end""",
    'w32_frame_end':"""after update of status on commands
      when old.status='w30_hold' and new.status<>'w30_hold'
      begin
        update devices set view_until=(select prior from w32_frames where command=new.id)
          where id=new.device_id and view_until=(select until_at from w32_frames where command=new.id);
        delete from w32_frames where command=new.id;
      end""",
    'w32_release':"""after update of status on commands
      when old.status in ('w31_hold','w30_hold') and new.status='queued' and (
        not exists(select 1 from w30_live d join assignments a on a.device_id=d.id
          where d.id=new.device_id and a.id=new.assignment_id and a.status='running'
            and (json_extract(new.payload,'$.account_key') is null or json_extract(new.payload,'$.account_key')=d.account_key)
            and not exists(select 1 from inbox_items i where i.id=a.inbox_id and i.account_key is not d.account_key))
        or exists(select 1 from chat_groups g join campaigns p on p.id=g.campaign_id
            where g.device_id=new.device_id and p.status='active' and g.status='running')
        or (old.status='w30_hold' and not exists(
           select 1 from w30_events w join w30_greet g on g.assignment=w.assignment and g.name=w.name and g.account=w.account
           join w30_live d on d.id=w.device and d.account_key=w.account
           where w.assignment=new.assignment_id and w.device=new.device_id and w.kind='friend' and w.state='ready'))
        or (old.status='w30_hold' and exists(
          select 1 from w30_events w join inbox_items f on f.id=w.inbox_id
          where w.assignment=new.assignment_id and (
            trim(f.contact) in ('新的朋友','朋友推荐','微信','未知联系人','') or trim(f.contact)<>w.name
            or exists(select 1 from inbox_items i where i.id>f.id and i.device_id=w.device
             and i.account_key=w.account and trim(i.contact)=w.name and i.kind in ('text','image','note')
             and i.status not in ('skipped','echo'))))))
      begin
        update commands set status='cancelled',detail='接管、任务冲突或身份不明确，未放行',finished_at=current_timestamp where id=new.id;
        update assignments set status='cancelled',stop_repeat=1,last_error='接管、任务冲突或身份不明确，未放行'
            where id=new.assignment_id and status='running';
        update w30_events set state='stopped' where assignment=new.assignment_id and kind='friend';
        update inbox_items set status='manual' where id=(select inbox_id from assignments where id=new.assignment_id)
          and status in ('queued','doing');
        delete from w30_greet where assignment=new.assignment_id and not exists
          (select 1 from commands where assignment_id=new.assignment_id and json_extract(payload,'$.operation')='send_text');
      end""",
    'w32_friend_seen':"""after insert on w30_events when new.kind='friend'
       begin insert into w31_log(device,assignment,event,detail)
         values(new.device,new.assignment,'friend32',new.inbox_id||':'||new.state);end""",
    'w32_friend_change':"""after update of state,assignment on w30_events when new.kind='friend'
       and (old.state is not new.state or old.assignment is not new.assignment)
       begin insert into w31_log(device,assignment,event,detail)
         values(new.device,new.assignment,'friend32',new.inbox_id||':'||new.state);end""",
    'w32_private_prompt':"""after insert on assignments when new.inbox_id is not null and new.status='scheduled'
        and exists(select 1 from tasks where id=new.task_id and type='private')
        and json_valid(new.plan_template) and json_array_length(new.plan_template)=2
        and json_extract(new.plan_template,'$[0].operation')='open_inbox'
        and json_extract(new.plan_template,'$[1].op')='ai'
        and exists(select 1 from inbox_items where id=new.inbox_id and kind='text')
      begin
        update assignments set plan_template=json_set(plan_template,'$[1].prompt',
          json_extract(plan_template,'$[1].prompt')||char(10)||
          '先回答客户本轮问题。问地点时承接刚才明确的城市，直接写资料中存在的区域或门店，不明确先问城市。以前发过的资料不代表本轮已发，不得说这几家你先看、刚发了或暗示附件。只问是否招聘或地点时不要主动约面试，不重复催到店。')
          where id=new.id;
      end""",
    'w32_locations':location_rule()
    }

def location_rule():
    # Only after a private AI decision to send ordinary text. Never upgrade a silent,
    # manual, media, multi-intent or notes workflow into a send.
    return """after update of plan_json on assignments
    when new.inbox_id is not null and new.status='running' and new.plan_index=1
      and old.plan_json is not new.plan_json
      and exists(select 1 from tasks where id=new.task_id and type='private')
      and json_valid(new.plan_json) and json_array_length(new.plan_json) in (6,11)
      and json_extract(new.plan_json,'$[0].operation')='open_inbox'
      and json_extract(new.plan_json,'$[1].operation')='prepare'
      and json_extract(new.plan_json,'$[2].op')='deliver_text'
      and json_extract(new.plan_json,'$[2].source')='AI 直答'
      and json_extract(new.plan_json,'$[5].operation')='send_text'
      and (json_array_length(new.plan_json)=6 or
           (json_extract(new.plan_json,'$[6].operation')='prepare'
            and json_extract(new.plan_json,'$[7].source')='AI 直答'
            and json_extract(new.plan_json,'$[10].operation')='send_text'))
      and not exists(select 1 from json_each(new.plan_json) where json_extract(value,'$.operation')='send_note')
      and exists(select 1 from commands where assignment_id=new.id and status='done'
           and action='wechat' and json_extract(payload,'$.operation')='open_inbox' and detail='已核对私信会话')
    begin
      insert or replace into w32_answers(assignment,reply)
      select new.id,answer from (
      with
      stores as (select distinct trim(json_extract(j.value,'$.city')) city,trim(json_extract(j.value,'$.name')) shop
        from settings cfg,json_each(cfg.value,'$.stores') j
        where cfg.key='recruiting' and json_valid(cfg.value) and json_extract(cfg.value,'$.enabled')=1
        and length(trim(json_extract(j.value,'$.city'))) between 2 and 8
        and length(trim(json_extract(j.value,'$.name'))) between 2 and 36
        and coalesce(json_extract(j.value,'$.enabled'),1)=1),
      msg as (select i.*,rtrim(ltrim(replace(trim(i.text),' ',''),'，,。！!'),'？?。！!呀呢啊嘛～~') txt
        from inbox_items i join w30_live l on l.id=i.device_id and l.account_key=i.account_key
        where i.id=new.inbox_id and i.device_id=new.device_id and i.kind='text' and i.status='doing'
        and i.contact=json_extract(new.plan_json,'$[0].contact') and i.event_id=json_extract(new.plan_json,'$[0].event_id')
        and json_valid(new.plan_template) and instr(json_extract(new.plan_template,'$[1].prompt'),'通知原文：'||i.text||char(10))>0
        and not exists(select 1 from w30_blocked where id=i.id)
        and not exists(select 1 from contact_states s where s.account_key=i.account_key and s.contact=i.contact
          and (s.muted=1 or s.closed_for_manual=1 or s.declined=1))),
      norm as (select msg.*,case when substr(txt,1,2) in ('你好','您好') then ltrim(substr(txt,3),',，') else txt end body from msg),
      city_hits as (select distinct s.city from stores s,norm where instr(norm.body,s.city)>0),
      recent as (select i.text from inbox_items i,norm where i.device_id=norm.device_id and i.account_key=norm.account_key
        and i.contact=norm.contact and i.kind='text' and i.id<norm.id and i.status='done'
        and julianday(norm.created_at)-julianday(i.created_at) between 0 and 2.0/24
        order by i.id desc limit 1),
      prior as (select distinct city from stores,recent where instr(recent.text,city)>0),
      choice as (select body,case when (select count(*) from city_hits)=1 then (select city from city_hits)
        when (select count(*) from city_hits)=0 and (select count(*) from prior)=1 then (select city from prior) end city from norm),
      intent as (select city,replace(body,coalesce(city,''),'') question,body from choice),
      catalog as (select city,group_concat(label,'、') shops from
        (select distinct city,case when instr(shop,city)=1 and length(shop)>length(city) then substr(shop,length(city)+1) else shop end label from stores order by city,label) group by city),
      answer_row as (select case
        when question in ('有哪里的','有哪里','有哪几个地方','有哪些地方','在哪里','哪里有','有哪几家','有哪些门店','在哪','哪几个区','有哪个区的','有什么店','有哪些店','在哪个区','哪里的','在哪边','具体哪里','哪里','哪里招人','哪里还招人','哪边有','有哪几家店','哪些地方')
          then case when intent.city is null then '你想了解哪个城市的门店？'
               when length(shops)<=80 then intent.city||'这边有'||shops||'。你想了解哪家？'
               else intent.city||'有多家门店，你想了解哪个区？' end
        when question in ('还要人吗','还招聘吗','还招吗','还招人吗','要人吗','招人吗','还需要人吗','还要人不','还招不','招聘吗')
          and instr(body,intent.city)>0 and length(shops)<=80
          and substr(trim(json_extract(new.plan_json,'$[2].text')),1,3) in ('还招，','还招。','还招,','还招的','招的，','在招，','还要人')
          and instr(json_extract(new.plan_json,'$[2].text'),'不招')=0
          then '还招，你想了解'||intent.city||'哪个区的岗位？'
        end answer from intent left join catalog on intent.city=catalog.city)
      select answer from answer_row where length(answer)>0)
      where not exists(select 1 from commands where assignment_id=new.id and action='deliver_text');
      update assignments set plan_json=json_set(
          json_remove(plan_json,'$[10]','$[9]','$[8]','$[7]','$[6]'),
          '$[2].text',(select reply from w32_answers where assignment=new.id),
          '$[2].source','门店答复 W32',
          '$[5].text',(select reply from w32_answers where assignment=new.id))
        where id=new.id and exists(select 1 from w32_answers where assignment=new.id);
      insert into w31_log(device,assignment,event,detail) select new.device_id,new.id,'answer32','本轮直接说明地点'
        where exists(select 1 from w32_answers where assignment=new.id);
      delete from w32_answers where assignment=new.id;
    end"""
