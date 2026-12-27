"""1209 WeChat reception policy on top of W32. Does not start jobs or replay messages."""
from contextlib import closing
import sqlite3
import wechat_w32 as w32

VERSION = '20261227-W33'
OLD = '客户问城市/门店/其他店时，系统会按映射发笔记；你的 reply_text 是笔记之后接的一句自然追问，不要念笔记标题。'
RULE = """【1209 接待口径】
按 AI 接口霖哥人设，口语短句，先回答这一句，最多问一个最影响到店的问题。确认过的不再问。目标是帮愿意来的人定下到店安排，不为凑资料追问。演示里的数字、承诺和地址不是门店资料。
只问还招不招就简短回答，不擅自指定门店，不催约。问哪些地方就按本次明确的城市列真实区域，没说城市时承接上一轮，指向不清只问城市。不要假定这轮发过笔记，不要说刚发了或这几家你先看。笔记由中控选，不能把其他店的待遇混进来。
问底薪、提成、押金、住宿费等先按当前门店和模式答，缺数据就静默，不套别店。底薪给资料里的区间，以面试为准。客户提供个人资料后接住资料，直接推进具体时间或对接，不再问哪天方便；已说今天就沿用今天。只有资料里有明确地址才引用，不虚构已发送定位、拉群或预约。
客户说再看看就简单收尾，不挽留。议价、保证收入、投诉、违法或敏感问题转人工。没把握时 reply_text 留空，不用模板补齐。只返回 reply_text 和 need_manual。
承接同会话上下文。先合并理解对方连续补充的信息，先答未解决的关键问题，再决定是否需要追问。不要按每条消息逐句反问，不复读、不套用固定面试话术。优先承接上一轮的城市、意向、已确认时间和顾虑，不凭昵称推断身份。对方已经确认面试安排后停止邀约。对方拒绝、已约定、要求人工或已静默，不做自动跟进。"""

PRIVATE = """new.inbox_id is not null and exists(select 1 from tasks where id=new.task_id and type='private')
 and exists(select 1 from settings where key='recruiting' and json_valid(value)
     and json_extract(value,'$.enabled')=1 and json_extract(value,'$.ai_natural_chat')=1)"""

def prompt_sql():
    rule=RULE.replace("'","''")
    def fix(col):
        p=f"json_extract({col},'$[1].prompt')"
        return f"""case when json_valid({col}) and json_extract({col},'$[0].operation')='open_inbox'
              and json_extract({col},'$[1].op')='ai' and typeof({p})='text' and instr({p},'【1209 接待口径】')=0
              then json_set({col},'$[1].prompt',replace({p},'{OLD}','')||char(10)||'{rule}') else {col} end"""
    return f"""after insert on assignments when {PRIVATE} and new.status in ('scheduled','running')
      and exists(select 1 from inbox_items where id=new.inbox_id and kind in ('text','image','note'))
      begin update assignments set plan_template={fix('plan_template')},plan_json={fix('plan_json')}
        where id=new.id; end"""

# Snapshot the existing note history at successful open. SQLAlchemy saves proposed
# titles before delivery. Only acknowledged titles may enter sent_notes.
OPEN = """after update of status on commands when new.action='wechat' and new.status='done'
 and old.status<>'done' and new.detail='已核对私信会话' and json_extract(new.payload,'$.operation')='open_inbox'
 begin
 insert or ignore into w33_round(assignment,device,account,contact,confirmed)
 select a.id,i.device_id,i.account_key,i.contact,coalesce(nullif(s.sent_notes,''),'[]')
 from assignments a join tasks t on t.id=a.task_id and t.type='private'
 join inbox_items i on i.id=a.inbox_id and i.device_id=a.device_id
 join w30_live l on l.id=i.device_id and l.account_key=i.account_key
 left join contact_states s on s.account_key=i.account_key and s.contact=i.contact
 where a.id=new.assignment_id and a.device_id=new.device_id and a.status='running'
 and exists(select 1 from settings where key='recruiting' and json_valid(value)
    and json_extract(value,'$.enabled')=1 and json_extract(value,'$.ai_natural_chat')=1)
 and i.account_key=json_extract(new.payload,'$.account_key')
 and trim(i.contact)<>'' and json_valid(coalesce(nullif(s.sent_notes,''),'[]'))
 and json_type(coalesce(nullif(s.sent_notes,''),'[]'))='array'
 and not exists(select 1 from w30_blocked where id=i.id);
 end"""

def reserve(event):
    return f"""after {event} on contact_states when json_valid(new.sent_notes)
      and json_type(new.sent_notes)='array' and json_array_length(new.sent_notes)>0
      and exists(select 1 from w33_round r join assignments a on a.id=r.assignment
          where r.account=new.account_key and r.contact=new.contact and r.device=new.device_id
          and a.status='running' and exists(select 1 from json_each(new.sent_notes) j
            where j.value not in (select value from json_each(r.confirmed))))
      begin
        update contact_states set sent_notes=(select r.confirmed from w33_round r
            join assignments a on a.id=r.assignment where a.status='running'
            and r.account=new.account_key and r.contact=new.contact and r.device=new.device_id
            order by r.assignment desc limit 1) where id=new.id;
      end"""

RECEIPT = """after update of status on commands when new.action='wechat' and new.status='done'
 and old.status<>'done' and new.detail='已从微信收藏发送笔记'
 and json_extract(new.payload,'$.operation')='send_note'
 and length(trim(json_extract(new.payload,'$.text')))>0
 and exists(select 1 from w33_round where assignment=new.assignment_id and device=new.device_id
        and account=json_extract(new.payload,'$.account_key'))
 begin
  update w33_round set confirmed=json_insert(confirmed,'$[#]',json_extract(new.payload,'$.text'))
   where assignment=new.assignment_id and json_extract(new.payload,'$.text') not in (select value from json_each(confirmed));
  update contact_states set sent_notes=json_insert(coalesce(nullif(sent_notes,''),'[]'),'$[#]',json_extract(new.payload,'$.text'))
   where id in (select s.id from contact_states s join w33_round r on r.account=s.account_key and r.contact=s.contact
             where r.assignment=new.assignment_id and r.device=s.device_id)
    and json_extract(new.payload,'$.text') not in (select value from json_each(coalesce(nullif(sent_notes,''),'[]')));
 end"""
FINISH = """after update of status on assignments when old.status='running' and new.status in ('failed','cancelled','success')
 begin delete from w33_round where assignment=new.id; end"""
# Only edit an already-approved, verified AI text turn. No outgoing command is
# inserted here. Notes on an explicit store query keep the native title check.
PLAN = f"""after update of plan_json on assignments when {PRIVATE}
 and new.status='running' and new.plan_index=1 and old.plan_json is not new.plan_json
 and json_valid(new.plan_json) and json_extract(new.plan_json,'$[0].operation')='open_inbox'
 and json_extract(new.plan_json,'$[#-1].operation')='send_text'
 and exists(select 1 from w33_round where assignment=new.id and device=new.device_id)
 and not exists(select 1 from commands where assignment_id=new.id and step_index>=1)
 and not exists(select 1 from w33_edit where assignment=new.id)
 begin
 insert or ignore into w33_edit(assignment,plan,why)
 with
 part as (select key k,value v,json_extract(value,'$.operation') act,json_extract(value,'$.op') op,
    json_extract(value,'$.text') words from json_each(new.plan_json)),
 info as (select count(*) total, count(*) filter(where act='send_note') notes,
  count(*) filter(where op='deliver_text') msgs,
  group_concat(words,' ') filter(where op='deliver_text') reply,
  group_concat(words,' ') filter(where act='send_note') titles from part),
 msg as (select i.*,b.*,r.confirmed,
   rtrim(replace(trim(i.text),' ',''),'？?。！!呀呢啊嘛～~') txt
  from inbox_items i join w33_round r on r.assignment=new.id and r.contact=i.contact and r.account=i.account_key
  join w30_live l on l.id=i.device_id and l.account_key=i.account_key cross join info b
  where i.id=new.inbox_id and i.device_id=new.device_id and i.kind='text' and i.status='doing'
   and i.contact=json_extract(new.plan_json,'$[0].contact') and i.event_id=json_extract(new.plan_json,'$[0].event_id')
   and b.total=1+b.notes+5*b.msgs and b.msgs in (1,2) and trim(b.reply)<>''
   and not exists(select 1 from part p where p.k between 1 and b.notes and p.act is not 'send_note')
   and not exists(select 1 from part p where p.k>b.notes and case (p.k-b.notes)%5
    when 1 then p.act is not 'prepare'
    when 2 then p.op is not 'deliver_text' or json_extract(p.v,'$.source') is not 'AI 直答' or coalesce(trim(p.words),'')=''
    when 3 then p.act is not 'restore_focus'
    when 4 then p.op is not 'hid_paste'
    else p.act is not 'send_text' or p.words is not (select words from part where k=p.k-3) end)
   and not exists(select 1 from w30_blocked where id=i.id)
   and not exists(select 1 from contact_states where account_key=i.account_key and contact=i.contact
                    and (muted=1 or declined=1 or closed_for_manual=1))),
 stores as (select distinct trim(json_extract(j.value,'$.city')) city,trim(json_extract(j.value,'$.name')) shop
    from settings s,json_each(s.value,'$.stores') j where s.key='recruiting' and json_valid(s.value)
    and coalesce(json_extract(j.value,'$.enabled'),1)=1 and length(trim(json_extract(j.value,'$.city'))) between 2 and 8
    and length(trim(json_extract(j.value,'$.name'))) between 2 and 36),
 recent as (select i.text from inbox_items i,msg m where i.device_id=m.device_id and i.account_key=m.account_key
   and i.contact=m.contact and i.kind='text' and i.id<m.id and i.status='done'
   and julianday(m.created_at)-julianday(i.created_at) between 0 and 2.0/24 order by i.id desc limit 1),
 cities as (select distinct city from stores,msg where instr(msg.txt,city)>0),
 prior as (select distinct city from stores,recent where instr(recent.text,city)>0),
 picked as (select msg.*,case when (select count(*) from cities)=1 then (select city from cities)
    when (select count(*) from cities)=0 and (select count(*) from prior)=1 then (select city from prior) end city,
    case when substr(txt,1,2) in ('你好','您好') then ltrim(substr(txt,3),',，') else txt end body from msg),
 intent as (select p.*,replace(body,coalesce(p.city,''),'') question,
   (select group_concat(label,'、') from (select distinct case when instr(shop,p.city)=1 and length(shop)>length(p.city)
     then trim(replace(substr(shop,length(p.city)+1,instr(shop||' ',' ')-length(p.city)-1),'CLUB','')) else shop end label from stores where city=p.city order by label)) shops
   from picked p),
 match as (select i.*,
    question in ('还要人吗','还招聘吗','还招吗','还招人吗','要人吗','招人吗','还需要人吗','还要人不','还招不','招聘吗','还招人不','还缺人吗') hiring,
    question in ('有哪里的','有哪里','有哪几个地方','有哪些地方','在哪里','哪里有','有哪几家','有哪些门店','在哪','哪几个区','有哪个区的','有什么店','有哪些店','在哪个区','哪里的','在哪边','具体哪里','哪里','哪里招人','哪里还招人','哪边有','有哪几家店','哪些地方') location,
    (instr(reply,'这几家') or instr(reply,'看下') or instr(reply,'发你') or instr(reply,'刚发') or instr(reply,'看一下') or instr(reply,'笔记')) points,
    exists(select 1 from settings s,json_each(s.value,'$.city_notes') j,json_each(j.value,'$.keywords') kw
      where s.key='recruiting' and length(kw.value)>=2 and instr(lower(i.reply),lower(kw.value))>0
      and instr(lower(coalesce(i.titles,'')),lower(kw.value))=0
      and not exists(select 1 from json_each(j.value,'$.notes') nn where instr(coalesce(i.titles,''),nn.value)>0)) wrong
   from intent i),
 decision as (select m.*,
    case
     when hiring and instr(body,city)>0 and substr(trim(reply),1,3) in ('还招，','还招。','还招,','还招的','招的，','在招，','还要人','招的。','在招的')
       and instr(reply,'不招')=0 and instr(reply,'暂时')=0 and instr(reply,'只招')=0
       and (notes>0 or points or instr(reply,'面试') or instr(reply,'店长') or instr(reply,'几个人') or wrong)
       then '还招，你想了解'||city||'哪个区的岗位？'
     when location and notes=0 and (points or instr(reply,'面试') or instr(reply,'店长') or city is null
        or not exists(select 1 from stores where stores.city=m.city and instr(m.reply,substr(shop,length(m.city)+1,2))>0))
       then case when city is null then '你想了解哪个城市的门店？'
           when length(shops)+length(city)<=27 then city||'有'||shops
           else '你想了解'||city||'哪个区的门店？' end
    end answer,
    case when notes>0 and wrong then 1 else 0 end mismatch
    from match m),
 revised as (select d.*,
    case when answer is not null then (select json_group_array(json(case
         when k in (notes+2,notes+5) then json_set(v,'$.text',answer) else v end))
        from (select * from part where k=0 or k between d.notes+1 and d.notes+5 order by k))
     when mismatch then (select json_group_array(json(v)) from (select * from part where k<=d.notes order by k))
    end final from decision d)
 select new.id,final,case when answer is not null and hiring then '仅问招聘，去掉无关笔记或抢约'
    when answer is not null then '按本轮城市说明地点' else '笔记与文案指向不同门店，拦下文案' end
 from revised where final is not null and json_array_length(final)>1;
 update assignments set plan_json=(select plan from w33_edit where assignment=new.id)
    where id=new.id and exists(select 1 from w33_edit where assignment=new.id);
 insert into w31_log(device,assignment,event,detail)
   select new.device_id,new.id,'policy33',why from w33_edit where assignment=new.id;
 delete from w33_edit where assignment=new.id;
 end"""

# Do not release a note if the native plan targets a different named location
# or a previously acknowledged title. Require a matching, live private round.
GUARD = """after insert on commands when new.action='wechat' and new.status='queued'
 and json_extract(new.payload,'$.operation')='send_note'
 and exists(select 1 from w33_round where assignment=new.assignment_id)
 and exists(select 1 from w33_round r join assignments a on a.id=r.assignment join inbox_items i on i.id=a.inbox_id
   where r.assignment=new.assignment_id and (
   r.account is not json_extract(new.payload,'$.account_key') or r.device<>new.device_id
   or not exists(select 1 from w30_live where id=r.device and account_key=r.account)
   or exists(select 1 from w30_blocked where id=i.id)
   or exists(select 1 from contact_states where account_key=r.account and contact=r.contact and (muted or closed_for_manual or declined))
   or exists(select 1 from json_each(r.confirmed) where value=json_extract(new.payload,'$.text'))
   or exists(select 1 from settings s,json_each(s.value,'$.city_notes') j,json_each(j.value,'$.keywords') k
     where s.key='recruiting' and length(k.value)>=2 and instr(lower(i.text),lower(k.value))>0
     and not exists(select 1 from json_each(s.value,'$.city_notes') g,json_each(g.value,'$.keywords') kw,json_each(g.value,'$.notes') n
       where lower(kw.value)=lower(k.value) and n.value=json_extract(new.payload,'$.text'))
     and not exists(select 1 from json_each(s.value,'$.city_notes') g,json_each(g.value,'$.notes') n
       where n.value=json_extract(new.payload,'$.text') and instr(lower(n.value),lower(k.value))>0))))
 begin
  update commands set status='cancelled',detail='笔记重复、地区不符或接待条件变化，未发送',finished_at=current_timestamp where id=new.id and status='queued';
  update assignments set status='cancelled',stop_repeat=1,last_error='笔记重复、地区不符或接待条件变化，未发送'
    where id=new.assignment_id and status='running';
  update inbox_items set status='manual' where id=(select inbox_id from assignments where id=new.assignment_id) and status in ('queued','doing');
 end"""

# An empty AI answer must not start a standalone collection send.
EMPTY = f"""after update of plan_json on assignments when {PRIVATE} and new.status='running'
 and new.plan_index=1 and old.plan_json is not new.plan_json and json_valid(new.plan_json)
 and json_extract(new.plan_json,'$[0].operation')='open_inbox'
 and json_extract(new.plan_json,'$[1].operation')='send_note'
 and exists(select 1 from w33_round where assignment=new.id)
 and not exists(select 1 from w33_edit where assignment=new.id)
 and not exists(select 1 from json_each(new.plan_json) where key>0 and json_extract(value,'$.operation') is not 'send_note')
 and not exists(select 1 from commands where assignment_id=new.id and step_index>=1)
 begin
  update assignments set plan_json=json_array(json_extract(plan_json,'$[0]')) where id=new.id;
  insert into w31_log(device,assignment,event,detail) values(new.device_id,new.id,'policy33','AI 无文字，未单独推送笔记');
 end"""

def rules():
    return dict(w33_prompt=prompt_sql(),w33_open=OPEN,w33_insert=reserve('insert'),w33_update=reserve('update of sent_notes'),
                w33_receipt=RECEIPT,w33_finish=FINISH,w33_plan=PLAN,w33_guard=GUARD,w33_empty=EMPTY)

def install(c):
    c.execute("""create table if not exists w33_round(assignment integer primary key,device integer,account text,
        contact text,confirmed text not null)""")
    c.execute("create table if not exists w33_edit(assignment integer primary key,plan text not null,why text)")
    for name in ('w32_private_prompt','w32_locations',*rules()):
        c.execute('drop trigger if exists '+name)
    for name,rule in rules().items():
        c.execute('create trigger '+name+' '+rule)
    c.execute("delete from w33_round where assignment not in (select id from assignments where status='running')")

def rollback(c):
    for name in rules():
        c.execute('drop trigger if exists '+name)
    for name in ('w33_edit','w33_round'):
        c.execute('drop table if exists '+name)
    w32.install(c)

def deploy(path):
    with closing(sqlite3.connect(path,timeout=8)) as c,c:
        c.execute('begin immediate')
        w32.install(c)
        install(c)
