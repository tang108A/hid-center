"""WeChat W30 rules, W31 revision. Persistent inbox routing and one-shot phone commands."""
import io,json,sqlite3,subprocess,sys,time
from contextlib import closing
from pathlib import Path
from datetime import datetime
from PIL import Image

VERSION='20261226-W31'
BAD=('新的朋友','微信','WeChat','群聊','未知联系人','朋友推荐','')
def valid(name):
    return bool(name and name.strip() not in BAD and not any(c in name for c in '\r\n?？，') and len(name)<=32)

def connect(path):
    c=sqlite3.connect(path,timeout=10)
    c.row_factory=sqlite3.Row
    return c

def configure(path,cfg):
    ids=sorted(set(int(i) for i in cfg.get('devices') or []))
    enabled=int(bool(cfg.get('enabled') and cfg.get('listen_codes')))
    with closing(connect(path)) as c,c:
        c.execute("insert or replace into w30_config values(1,?,?)",(enabled,json.dumps(ids)))

def install(path,cfg):
    with closing(connect(path)) as c,c:
        c.executescript("""
        BEGIN IMMEDIATE;
        -- Rebuilt every start, so an upgraded rule replaces the stored one.
        DROP TRIGGER IF EXISTS w30_route;
        DROP TRIGGER IF EXISTS w30_archive;
        DROP TRIGGER IF EXISTS w30_review;
        DROP TRIGGER IF EXISTS w30_block_assign;
        DROP TRIGGER IF EXISTS w30_block_command;
        DROP TRIGGER IF EXISTS w30_mute;
        DROP TRIGGER IF EXISTS w30_join;
        DROP TRIGGER IF EXISTS w30_receipt;
        DROP TRIGGER IF EXISTS w30_no_redelivery;
        DROP TRIGGER IF EXISTS w30_stop_extra;
        DROP TRIGGER IF EXISTS w30_bind;
        DROP TRIGGER IF EXISTS w30_friend_guard;
        DROP VIEW IF EXISTS w30_blocked;
        CREATE TABLE IF NOT EXISTS w30_config(id integer primary key,enabled integer,devices text);
        CREATE TABLE IF NOT EXISTS w30_events(
          inbox_id INTEGER PRIMARY KEY,kind TEXT,device INTEGER,account TEXT,name TEXT,
          state TEXT,assignment INTEGER UNIQUE,created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS w30_groups(
          account TEXT NOT NULL,name TEXT NOT NULL,device INTEGER,source INTEGER UNIQUE,
          task INTEGER UNIQUE,command INTEGER UNIQUE,state TEXT,updated TEXT DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY(account,name));
        CREATE TABLE IF NOT EXISTS w30_greet(
          account TEXT,name TEXT,assignment INTEGER UNIQUE,created TEXT DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY(account,name));
        CREATE INDEX IF NOT EXISTS ix_w30_events ON w30_events(kind,state,device);
        CREATE VIEW IF NOT EXISTS w30_live AS SELECT id,account_key FROM devices
         WHERE enabled=1 AND control_mode='auto' AND trim(coalesce(account_key,''))<>''
           AND (select json_extract(value,'$.active_platform') from settings where key='platform_gate')='wechat';
        CREATE VIEW IF NOT EXISTS w30_silent AS SELECT account_key,trim(contact) name
          FROM contact_states WHERE muted=1;
        CREATE VIEW IF NOT EXISTS w30_blocked AS SELECT i.id FROM inbox_items i
          WHERE EXISTS(SELECT 1 FROM w30_silent s WHERE s.account_key IS i.account_key AND s.name=trim(i.contact))
             OR EXISTS(SELECT 1 FROM w30_events w WHERE w.inbox_id=i.id AND kind in ('code','silent','notice'));

        CREATE TRIGGER IF NOT EXISTS w30_route AFTER INSERT ON inbox_items
        BEGIN
          INSERT OR IGNORE INTO w30_events(inbox_id,kind,device,account,name,state)
            SELECT new.id,'silent',new.device_id,new.account_key,trim(new.contact),'archived'
            WHERE EXISTS(SELECT 1 FROM w30_silent WHERE account_key IS new.account_key AND name=trim(new.contact));
          INSERT OR IGNORE INTO w30_events(inbox_id,kind,device,account,name,state)
            SELECT new.id,'code',new.device_id,new.account_key,trim(new.contact),
             CASE WHEN new.status IN ('queued','pending','manual') AND EXISTS(
              SELECT 1 FROM w30_config g,w30_live l WHERE g.enabled=1 AND l.id=new.device_id
              AND l.account_key=new.account_key AND (json_array_length(g.devices)=0
              OR new.device_id IN (SELECT value FROM json_each(g.devices)))) THEN 'new' ELSE 'inactive' END
            WHERE new.kind='text' AND new.status NOT IN ('echo','skipped')
              AND instr(replace(replace(replace(replace(replace(trim(new.text),' ',''),char(9),''),char(10),''),char(13),''),'　',''),'8877进群')>0;
          INSERT OR IGNORE INTO w30_events(inbox_id,kind,device,account,name,state)
            SELECT new.id,'friend',new.device_id,new.account_key,trim(new.contact),'new'
            WHERE new.kind='friend' AND trim(coalesce(new.event_id,''))<>'' AND new.status NOT IN ('skipped','echo')
              AND EXISTS(SELECT 1 FROM w30_live WHERE id=new.device_id AND account_key=new.account_key)
              AND NOT EXISTS(SELECT 1 FROM inbox_items WHERE device_id=new.device_id AND account_key=new.account_key
                AND event_id=new.event_id AND id<>new.id);
          UPDATE inbox_items SET status='skipped' WHERE id=new.id AND id IN (SELECT id FROM w30_blocked WHERE id=new.id);
        END;
        CREATE TRIGGER IF NOT EXISTS w30_archive AFTER UPDATE OF status ON inbox_items
          WHEN new.status NOT IN ('done','skipped','echo') AND EXISTS(SELECT 1 FROM w30_blocked WHERE id=new.id)
          BEGIN UPDATE inbox_items SET status='skipped' WHERE id=new.id; END;
        CREATE TRIGGER IF NOT EXISTS w30_review AFTER INSERT ON hid_u2_review
          WHEN EXISTS(SELECT 1 FROM w30_blocked WHERE id=new.inbox_id)
          BEGIN UPDATE hid_u2_review SET decision='archived',reviewed=CURRENT_TIMESTAMP WHERE inbox_id=new.inbox_id AND coalesce(decision,'')=''; END;
        CREATE TRIGGER IF NOT EXISTS w30_block_assign AFTER INSERT ON assignments
          WHEN EXISTS(SELECT 1 FROM w30_blocked WHERE id=new.inbox_id)
          BEGIN UPDATE assignments SET status='cancelled',stop_repeat=1,last_error='静默留存或进群专用，禁止普通回复' WHERE id=new.id; END;
        CREATE TRIGGER IF NOT EXISTS w30_block_command AFTER INSERT ON commands
          WHEN EXISTS(SELECT 1 FROM assignments WHERE id=new.assignment_id AND (inbox_id IN (SELECT id FROM w30_blocked WHERE id=assignments.inbox_id) OR last_error='收到进群暗号，停止原回复'))
          BEGIN UPDATE commands SET status='cancelled',detail='W30 已拦截普通回复' WHERE id=new.id; END;

        CREATE TRIGGER IF NOT EXISTS w30_mute AFTER UPDATE OF muted ON contact_states WHEN new.muted=1
        BEGIN
          INSERT OR IGNORE INTO w30_events(inbox_id,kind,device,account,name,state)
            SELECT id,'silent',device_id,account_key,trim(contact),'archived' FROM inbox_items
            WHERE account_key IS new.account_key AND trim(contact)=trim(new.contact) AND status IN ('manual','failed','pending','queued','doing');
          UPDATE inbox_items SET status='skipped' WHERE account_key IS new.account_key AND trim(contact)=trim(new.contact)
            AND status IN ('manual','failed','pending','queued','doing');
          UPDATE hid_u2_review SET decision='archived',reviewed=CURRENT_TIMESTAMP WHERE coalesce(decision,'')=''
            AND inbox_id IN (SELECT id FROM inbox_items WHERE account_key IS new.account_key AND trim(contact)=trim(new.contact));
          UPDATE w30_events SET state='muted' WHERE account IS new.account_key AND name=trim(new.contact) AND state IN ('new','armed','checking','ready');
          UPDATE w30_groups SET state='muted' WHERE account IS new.account_key AND name=trim(new.contact) AND state IN ('pending','reserved');
          UPDATE commands SET status='cancelled',detail='W30 免打扰' WHERE status IN ('queued','w30_hold','w31_hold')
            AND (id IN (SELECT command FROM w30_groups WHERE account IS new.account_key AND name=trim(new.contact))
            OR assignment_id IN (SELECT assignment FROM w30_events WHERE account IS new.account_key AND name=trim(new.contact))
            OR assignment_id IN (SELECT a.id FROM assignments a JOIN inbox_items i ON i.id=a.inbox_id
              WHERE i.account_key IS new.account_key AND trim(i.contact)=trim(new.contact)));
          UPDATE assignments SET status='cancelled',stop_repeat=1,last_error='W30 免打扰' WHERE status IN ('scheduled','running','held','pending')
            AND (id IN (SELECT assignment FROM w30_events WHERE account IS new.account_key AND name=trim(new.contact))
            OR inbox_id IN (SELECT id FROM inbox_items WHERE account_key IS new.account_key AND trim(contact)=trim(new.contact)));
        END;

        CREATE TRIGGER IF NOT EXISTS w30_join AFTER INSERT ON commands
          WHEN new.action='wechat' AND json_valid(new.payload) AND json_extract(new.payload,'$.operation')='join_group_card'
          BEGIN
            UPDATE w30_groups SET command=new.id,state='issued',updated=CURRENT_TIMESTAMP
             WHERE task=json_extract(new.payload,'$.workflow_id') AND device=new.device_id AND state='reserved'
              AND name=trim(json_extract(new.payload,'$.contact')) AND command IS NULL
              AND EXISTS(SELECT 1 FROM w30_live WHERE id=new.device_id AND account_key=w30_groups.account)
              AND NOT EXISTS(SELECT 1 FROM w30_silent s WHERE s.account_key=w30_groups.account AND s.name=w30_groups.name);
            UPDATE commands SET status='cancelled',detail='无授权暗号或已处理，禁止重复点击' WHERE id=new.id
              AND NOT EXISTS(SELECT 1 FROM w30_groups WHERE command=new.id);
          END;
        CREATE TRIGGER IF NOT EXISTS w30_receipt AFTER UPDATE OF status,detail ON commands
         WHEN new.status IN ('done','failed','cancelled') AND EXISTS(SELECT 1 FROM w30_groups WHERE command=new.id)
         BEGIN
           UPDATE w30_groups SET state=CASE WHEN new.status='done' AND new.detail LIKE 'joined:%' THEN 'joined'
             WHEN new.status='done' AND new.detail LIKE 'already:%' THEN 'already'
             WHEN new.status='done' AND new.detail LIKE 'no_more_cards%' THEN 'no_card' ELSE 'unknown' END,
             updated=CURRENT_TIMESTAMP WHERE command=new.id AND state NOT IN ('joined','already');
         END;
        CREATE TRIGGER IF NOT EXISTS w30_no_redelivery BEFORE UPDATE OF status,delivery_count ON commands
          WHEN EXISTS(SELECT 1 FROM w30_groups WHERE command=new.id)
           AND (new.status='queued' AND old.status<>'queued' OR new.delivery_count>1)
          BEGIN SELECT RAISE(ABORT,'W30 禁止重复投递进群点击'); END;
        CREATE TRIGGER IF NOT EXISTS w30_stop_extra AFTER INSERT ON w30_events
          WHEN new.kind='code' AND new.state='new'
          BEGIN
            UPDATE commands SET status='cancelled',detail='联系人已发进群暗号，停止原回复' WHERE status IN ('queued','w30_hold','w31_hold')
              AND assignment_id IN (SELECT a.id FROM assignments a LEFT JOIN inbox_items i ON i.id=a.inbox_id
                LEFT JOIN w30_events w ON w.assignment=a.id WHERE (i.account_key=new.account AND trim(i.contact)=new.name)
                OR (w.account=new.account AND w.name=new.name));
            UPDATE assignments SET status='cancelled',stop_repeat=1,last_error='收到进群暗号，停止原回复'
              WHERE status IN ('scheduled','held','running','pending') AND
              (inbox_id IN (SELECT id FROM inbox_items WHERE account_key=new.account AND trim(contact)=new.name)
              OR id IN (SELECT assignment FROM w30_events WHERE account=new.account AND name=new.name));
          END;
        CREATE TRIGGER IF NOT EXISTS w30_bind AFTER INSERT ON assignments
          WHEN EXISTS(SELECT 1 FROM tasks WHERE id=new.task_id AND type='friends')
          BEGIN
            UPDATE w30_events SET assignment=new.id,state='checking' WHERE kind='friend' AND state='armed'
              AND device=new.device_id AND EXISTS(SELECT 1 FROM w30_live WHERE id=device AND account_key=account);
            UPDATE assignments SET status='cancelled',last_error='仅处理微信闸内新收到的好友事件',stop_repeat=1
              WHERE id=new.id AND NOT EXISTS(SELECT 1 FROM w30_events WHERE assignment=new.id);
          END;
        CREATE TRIGGER IF NOT EXISTS w30_friend_guard AFTER INSERT ON commands
          WHEN EXISTS(SELECT 1 FROM assignments a JOIN tasks t ON t.id=a.task_id WHERE t.type='friends' AND a.id=new.assignment_id)
          BEGIN
            UPDATE commands SET status='cancelled',detail='W30 无有效好友事件、联系人静默或重复动作' WHERE id=new.id AND (
              NOT EXISTS(SELECT 1 FROM w30_events w JOIN w30_live l ON l.id=w.device AND l.account_key=w.account
                WHERE w.assignment=new.assignment_id AND w.state IN ('checking','ready')
                 AND NOT EXISTS(SELECT 1 FROM w30_silent s WHERE s.account_key=w.account AND s.name=w.name))
              OR EXISTS(SELECT 1 FROM commands p WHERE p.assignment_id=new.assignment_id AND p.id<>new.id
                AND (p.step_index=new.step_index OR (p.action=new.action AND json_extract(p.payload,'$.operation')=json_extract(new.payload,'$.operation'))))
              OR (coalesce(new.step_index,0)=0 AND coalesce(json_extract(new.payload,'$.operation'),'')<>'accept_friend')
              OR (new.step_index>0 AND NOT EXISTS(SELECT 1 FROM commands p WHERE p.assignment_id=new.assignment_id
                AND p.status='done' AND p.detail='已通过好友并核对会话' AND json_extract(p.payload,'$.operation')='accept_friend')));
            UPDATE commands SET payload=json_set(payload,'$.contact',(SELECT name FROM w30_events WHERE assignment=new.assignment_id AND kind='friend'))
              WHERE id=new.id AND status IN ('queued','w31_hold') AND json_valid(payload) AND json_extract(payload,'$.operation')='accept_friend'
               AND EXISTS(SELECT 1 FROM w30_events WHERE assignment=new.assignment_id AND kind='friend');
            UPDATE commands SET status='w30_hold' WHERE id=new.id AND status='queued' AND new.step_index>0
              AND NOT EXISTS(SELECT 1 FROM w30_events WHERE assignment=new.assignment_id AND state='ready');
            UPDATE assignments SET status='cancelled',stop_repeat=1,last_error='好友身份未核实或出现重复动作，停止开场白'
              WHERE id=new.assignment_id AND EXISTS(SELECT 1 FROM commands WHERE id=new.id AND status='cancelled');
          END;
        UPDATE contact_states SET muted=1 WHERE muted=1 AND EXISTS(SELECT 1 FROM inbox_items i
          WHERE i.account_key IS contact_states.account_key AND trim(i.contact)=trim(contact_states.contact)
            AND i.status IN ('manual','pending','queued','failed','doing'));
        INSERT OR IGNORE INTO w30_groups(account,name,device,command,state)
          SELECT coalesce(nullif(json_extract(c.payload,'$.account_key'),''),d.account_key),trim(json_extract(c.payload,'$.contact')),
            c.device_id,c.id,CASE WHEN c.status='done' AND c.detail LIKE 'joined:%' THEN 'joined'
             WHEN c.status='done' AND c.detail LIKE 'already:%' THEN 'already' ELSE 'unknown' END
          FROM commands c JOIN devices d ON d.id=c.device_id WHERE c.action='wechat' AND json_valid(c.payload)
            AND json_extract(c.payload,'$.operation')='join_group_card' AND c.delivery_count>0
            AND c.detail<>'无授权暗号或已处理，禁止重复点击' ORDER BY c.id;
        COMMIT;
        """)
    configure(path,cfg)

def allow(cfg,dev):
    return cfg.get('enabled') and cfg.get('listen_codes') and (not cfg.get('devices') or dev in cfg['devices'])

def muted(c,acc,name):
    return c.execute("select 1 from w30_silent where account_key=? and name=?",(acc,name)).fetchone()

def group_events(path,cfg,create,active):
    with closing(connect(path)) as c,c:
        for w in c.execute("select * from w30_events where kind='code' and state='new' order by inbox_id limit 100").fetchall():
            dev,acc,name,src=w['device'],w['account'],w['name'],w['inbox_id']
            state='inactive'
            if active and allow(cfg,dev) and valid(name) and c.execute("select 1 from w30_live where id=? and account_key=?",(dev,acc)).fetchone() and not muted(c,acc,name):
                if c.execute("select 1 from hid_u2_review where inbox_id=? and reason like '%不明确%'",(src,)).fetchone():
                    state='identity'
                else:
                    c.execute("insert or ignore into w30_groups(account,name,device,source,state) values(?,?,?,?,'pending')",(acc,name,dev,src))
                    state='claimed' if c.execute("select 1 from w30_groups where source=?",(src,)).fetchone() else 'duplicate'
            c.execute('update w30_events set state=? where inbox_id=?',(state,src))
        c.commit()
        if active:
            for w in c.execute("select * from w30_groups where task is null and state='pending'").fetchall():
                if not allow(cfg,w['device']):continue
                task=create(w['device'],w['name'],w['source'],paused=False)
                if task:c.execute('update w30_groups set task=? where source=? and task is null',(task,w['source']))

def group_ready(path,cfg,t,reserve=False):
    if not allow(cfg,t['device_id']) or not t['source_inbox_id']:return False
    with closing(connect(path)) as c,c:
        c.execute('begin immediate')
        r=c.execute("""select g.* from w30_groups g join w30_live l on l.id=g.device and l.account_key=g.account
              where task=? and source=? and g.name=? and device=? and g.state='pending' and command is null""",
              (t['id'],t['source_inbox_id'],t['contact'],t['device_id'])).fetchone()
        if not r or muted(c,r['account'],r['name']) or c.execute("select 1 from contact_states where account_key=? and trim(contact)=? and closed_for_manual=1",(r['account'],r['name'])).fetchone():return False
        if c.execute("select 1 from sqlite_master where name='w35_uncertain'").fetchone() and c.execute(
            "select 1 from w35_uncertain where device=? and account=? and name=?",(r['device'],r['account'],r['name'])).fetchone():return False
        if reserve:
            c.execute("update w30_groups set state='reserved',updated=CURRENT_TIMESTAMP where task=?",(t['id'],))
        return True

def schedule(path,ready,active,home=lambda dev:True):
    with closing(connect(path)) as c,c:
        rows=c.execute("select * from w30_events where kind='friend' and state='new' order by inbox_id limit 30").fetchall()
        for w in rows:
            dev,acc,name=w['device'],w['account'],w['name']
            why=('muted' if muted(c,acc,name) else 'expired' if c.execute("select julianday('now')-julianday(?)>1.0/48",(w['created'],)).fetchone()[0]
                else 'inactive' if not active or not c.execute("select 1 from w30_live where id=? and account_key=?",(dev,acc)).fetchone() else '')
            if why:
                c.execute("update w30_events set state=? where inbox_id=?",(why,w['inbox_id']))
                c.commit()
                continue
            if not valid(name) or name in ('新的朋友','新朋友','朋友推荐','微信','未知联系人',''):
                # A notification badge alone doesn't identify a person. Never tap the first pending applicant.
                c.execute("update w30_events set state='identity' where inbox_id=? and state='new'",(w['inbox_id'],))
                c.execute("insert into w31_log(device,event,detail) values(?,'identity35','申请人不明确，未点击，请核实新的朋友')",(dev,))
                c.commit()
                continue
            if not ready(dev)[0] or not home(dev):continue
            c.execute('begin immediate')
            if c.execute("select 1 from assignments where device_id=? and status in ('scheduled','running','held','pending')",(dev,)).fetchone():
                c.rollback();continue
            t=c.execute("select id,content from tasks where type='friends' and status<>'cancelled' and length(trim(content))>0 order by id desc limit 1").fetchone()
            if not t or not c.execute("update w30_events set state='armed' where inbox_id=? and state='new'",(w['inbox_id'],)).rowcount:
                c.rollback();continue
            greeting=t['content'].strip()
            plan=json.dumps([dict(op='wechat',operation='accept_friend',contact=name),dict(op='wechat',operation='prepare'),
                dict(op='deliver_text',text=greeting),dict(op='wechat',operation='restore_focus'),
                dict(op='hid_paste',send_enter=False),dict(op='wechat',operation='send_text',text=greeting)],ensure_ascii=False)
            c.execute("update tasks set status='active',repeat=0,max_retries=0,repeat_limit=1 where id=?",(t['id'],))
            c.execute("""insert into assignments(task_id,device_id,status,attempt,plan_template,plan_json,plan_index,ai_state,
                next_run_at,last_error,selected_text,rounds,stop_repeat,updated_at,created_at)
                values(?,?,'scheduled',0,?,?,0,'',CURRENT_TIMESTAMP,'',?,0,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
                (t['id'],dev,plan,plan,greeting))
            c.commit()

def scan(raw):
    proc=subprocess.run([str(Path(sys.executable).with_name('python.exe')),'-B',str(Path(__file__).with_name('u2_reader.py'))],
        input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=8,creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:raise ValueError('OCR')
    return json.loads(proc.stdout)

def title(rows):
    names=[r['text'].strip() for r in rows if .27<r['cx']<.73 and .04<r['cy']<.112]
    if len(names)!=1 or not valid(names[0]) or names[0] in ('聊天信息','微信','通讯录','朋友权限','资料设置','微信团队','设置','发现','我') or names[0].endswith((')','）')):return ''
    return names[0]

def switch(rows,pic):
    # Only a positive switch in a matching WeChat settings page. Never unmute by inference.
    headers={r['text'] for r in rows if .27<r['cx']<.73 and .04<r['cy']<.112}
    keys={'消息免打扰','加入黑名单'}
    if not headers.intersection({'聊天信息','资料设置','朋友权限','设置备注和标签','更多信息'}):return ''
    if not any(r['text'] in ('置顶聊天','查找聊天记录','设置当前聊天背景','推荐给朋友','投诉','清空聊天记录','设置星标朋友','设置备注和标签') for r in rows):return ''
    w,h=pic.size
    for r in rows:
        if r['text'] not in keys or r['x']>.3:continue
        y=int(h*r['cy'])
        zone=pic.crop((int(w*.83),y-int(w*.024),int(w*.98),y+int(w*.024))).convert('RGB')
        green=sum(1 for rr,g,b in zone.getdata() if g>145 and g-rr>80 and g-b>25 and b>40)
        if green>zone.width*zone.height*.105:return r['text']
    return ''

class Observer:
    def __init__(self,path):
        self.path=path
        self.cache={}
        self.previous={}
        self.pending={}
        self.seen={}
    def check(self,device,account,name,now,reason):
        key=(device,account)
        if name:
            self.previous[key]=(name,now)
            self.pending.pop(key,None)
            return
        prev,at=self.previous.get(key,('',0))
        if not reason or not prev or now-at>18:
            self.pending.pop(key,None)
            return
        if self.pending.get(key)!=(prev,reason):
            self.pending[key]=(prev,reason)
            return
        with closing(connect(self.path)) as c,c:
            rows=c.execute("select id,muted from contact_states where account_key=? and device_id=? and trim(contact)=?",(account,device,prev)).fetchall()
            if not rows and valid(prev) and c.execute(
                "select 1 from inbox_items where device_id=? and account_key=? and trim(contact)=? and kind in ('text','note','image')",(device,account,prev)).fetchone():
                if not c.execute("select 1 from devices where id=? and account_key=?",(device,account)).fetchone():return
                c.execute("""insert or ignore into contact_states(device_id,account_key,contact,stage,city,store_id,mode,sent_notes,closed_for_manual,
                    busy_reply_count,followup_sent_count,declined,last_error,updated_at,created_at,muted)
                    values(?,?,?,'greeting','','','未知','[]',0,0,0,0,'',current_timestamp,current_timestamp,0)""",(device,account,prev))
                rows=c.execute("select id,muted from contact_states where account_key=? and device_id=? and trim(contact)=?",(account,device,prev)).fetchall()
            if len(rows)!=1 or rows[0]['muted']:return
            if not c.execute("select 1 from devices where id=? and account_key=?",(device,account)).fetchone():return
            ident=rows[0]['id']
            c.execute("update contact_states set muted=1,muted_at=CURRENT_TIMESTAMP,muted_source='手机双帧识别',muted_note=? where id=? and muted=0",(reason,ident))
            c.execute("insert into hid_f18_mute_events(contact_id,muted,source,note,created_at) values(?,1,'手机双帧识别',?,CURRENT_TIMESTAMP)",(ident,reason))
            self.previous.pop(key,None)
    def tick(self,active):
        with closing(connect(self.path)) as c,c:
            held=c.execute("""select w.device,w.account,w.name,w.assignment,q.id,q.created_at from commands q
              join w30_events w on w.assignment=q.assignment_id where q.status='w30_hold'""").fetchall()
            devices=c.execute("select id,account_key from devices where enabled=1 and phone_last_seen>=datetime('now','-45 seconds')").fetchall()
        if not active:
            self.previous.clear()
            self.pending.clear()
        for device,account in devices if active else []:
            f=Path(self.path).parent/'live'/('%d.jpg'%device)
            try:
                mtime=f.stat().st_mtime
                if time.time()-mtime>5 or mtime==self.cache.get(device):continue
                raw=f.read_bytes()
                if not raw or len(raw)>12000000:continue
                self.cache[device]=mtime
                rows=scan(raw)
                name=title(rows)
                why=switch(rows,Image.open(io.BytesIO(raw)))
                self.check(device,account,name,time.time(),why)
                for w in held:
                    if w['device']!=device or w['account']!=account or not name:continue
                    when=datetime.fromisoformat(w['created_at']+'+00:00').timestamp()
                    if mtime<when or time.time()-when>25:continue
                    self.seen[w['id']]=True
                    self.release(w,name)
            except (OSError,ValueError,subprocess.TimeoutExpired):continue
        with closing(connect(self.path)) as c,c:
            for w in held:
                why='已看到新画面，但会话身份不符' if self.seen.get(w['id']) else '通过好友后没有拿到新画面，无法核实会话'
                if c.execute("""update commands set status='cancelled',detail=?
                   where id=? and status='w30_hold' and (?=0 or created_at<datetime('now','-25 seconds'))""",(why+'，未发开场白',w['id'],int(active))).rowcount:
                    self.stop(c,w,why)
        self.seen={w['id']:True for w in held if self.seen.get(w['id'])}
    @staticmethod
    def stop(c,w,why='身份未核实、静默或已处理'):
        c.execute("update w30_events set state='stopped' where assignment=?",(w['assignment'],))
        c.execute("update assignments set status='cancelled',stop_repeat=1,last_error=? where id=?",(why+'，未发开场白',w['assignment']))
    def release(self,w,name):
        with closing(connect(self.path)) as c,c:
            c.execute('begin immediate')
            dev,acc,aid=w['device'],w['account'],w['assignment']
            if not c.execute("select 1 from commands where id=? and status='w30_hold'",(w['id'],)).fetchone():return
            if c.execute("""select 1 from inbox_items i join w30_events w on w.assignment=?
                where i.account_key=w.account and i.device_id=w.device and trim(i.contact)=w.name
                and i.id>w.inbox_id and i.kind in ('text','image','note') and i.status not in ('echo','skipped')""",(aid,)).fetchone():
                c.execute("update commands set status='cancelled',detail='已收到来信，不再开场' where id=?",(w['id'],))
                self.stop(c,w,'对方已有新来信')
                return
            if not (valid(name) and w['name']==name
                and c.execute("select 1 from w30_live where id=? and account_key=?",(dev,acc)).fetchone()
                and c.execute("select 1 from assignments where id=? and status='running'",(aid,)).fetchone()
                and not muted(c,acc,name)
                and not c.execute("select 1 from w30_events where kind='code' and account=? and name=? and created>=datetime('now','-30 minutes')",(acc,name)).fetchone()
                and not c.execute("select 1 from contact_states where account_key=? and (replace(trim(contact),' ','')=? and (muted=1 or closed_for_manual=1 or contact<>?))",(acc,name,name)).fetchone()
                and c.execute("insert or ignore into w30_greet(account,name,assignment) values(?,?,?)",(acc,name,aid)).rowcount):
                why=('联系人已静默' if muted(c,acc,name) else '这个联系人已经发过开场白' if c.execute("select 1 from w30_greet where account=? and name=?",(acc,name)).fetchone()
                    else '已看到新画面，但会话身份不符')
                c.execute("update commands set status='cancelled',detail=? where id=?",(why+'，未发开场白',w['id']))
                self.stop(c,w,why)
                return
            c.execute("update w30_events set state='ready',name=? where assignment=?",(name,aid))
            c.execute("update commands set status='queued' where id=?",(w['id'],))
