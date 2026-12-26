-- Empty table structure for offline WeChat tests. No records.
CREATE TABLE groups (
	id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);
CREATE TABLE tasks (
	id INTEGER NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	type VARCHAR(20) NOT NULL, 
	content TEXT, 
	prompt TEXT, 
	interval_sec FLOAT, 
	delay_min_sec FLOAT, 
	delay_max_sec FLOAT, 
	rate_limit_per_min INTEGER, 
	max_retries INTEGER, 
	account_slot INTEGER, 
	repeat BOOLEAN, 
	send_mode VARCHAR(20), 
	send_x FLOAT, 
	send_y FLOAT, 
	shot_chord VARCHAR(80), 
	copies TEXT, 
	copy_cursor INTEGER, 
	repeat_limit INTEGER, 
	window_start VARCHAR(8), 
	window_end VARCHAR(8), 
	verify_mode VARCHAR(20), 
	status VARCHAR(20), 
	created_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE copies_library (
	id INTEGER NOT NULL, 
	title VARCHAR(120), 
	content TEXT, 
	created_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE dialogue (
	id INTEGER NOT NULL, 
	account_key VARCHAR(80) NOT NULL, 
	role VARCHAR(16), 
	text TEXT, 
	task_id INTEGER, 
	device_id INTEGER, 
	created_at DATETIME, contact VARCHAR(120) DEFAULT '', source TEXT default '', 
	PRIMARY KEY (id)
);
CREATE TABLE campaigns (
	id INTEGER NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	content TEXT, 
	material_id INTEGER, 
	send_mode VARCHAR(20), 
	repeat_interval_min INTEGER, 
	search_x FLOAT, 
	search_y FLOAT, 
	result_x FLOAT, 
	result_y FLOAT, 
	send_x FLOAT, 
	send_y FLOAT, 
	status VARCHAR(20), 
	created_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE materials (
	id INTEGER NOT NULL, 
	title VARCHAR(120), 
	kind VARCHAR(20), 
	content TEXT, 
	path TEXT, 
	mime VARCHAR(40), 
	created_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE settings (
	"key" VARCHAR(40) NOT NULL, 
	value TEXT, 
	PRIMARY KEY ("key")
);
CREATE TABLE devices (
	id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	token VARCHAR(80) NOT NULL, 
	group_id INTEGER, 
	phone_label VARCHAR(80), 
	screen_w INTEGER, 
	screen_h INTEGER, 
	mouse_gain INTEGER, 
	enabled BOOLEAN, 
	note VARCHAR(200), 
	last_seen DATETIME, 
	esp_last_seen DATETIME, 
	phone_last_seen DATETIME, 
	phone_token VARCHAR(80), 
	account_key VARCHAR(80), 
	account_name VARCHAR(80), 
	model_name VARCHAR(80), 
	paste_mode VARCHAR(20), 
	paste_hold_ms INTEGER, 
	paste_x FLOAT, 
	paste_y FLOAT, 
	wake_key VARCHAR(40), 
	callback_url VARCHAR(300), 
	input_mode VARCHAR(20), 
	control_mode VARCHAR(20), 
	pointer_mode VARCHAR(20), 
	fw_version VARCHAR(40), 
	chip_id VARCHAR(40), 
	os_version VARCHAR(40), 
	line_name VARCHAR(80), 
	calibration TEXT, 
	quiet_until DATETIME, 
	view_until DATETIME, 
	outbound_text TEXT, 
	outbound_kind VARCHAR(20), 
	outbound_until DATETIME, 
	created_at DATETIME, profile_id INTEGER DEFAULT 0, 
	PRIMARY KEY (id), 
	FOREIGN KEY(group_id) REFERENCES groups (id)
);
CREATE TABLE assignments (
	id INTEGER NOT NULL, 
	task_id INTEGER NOT NULL, 
	device_id INTEGER NOT NULL, 
	status VARCHAR(20), 
	attempt INTEGER, 
	plan_template TEXT, 
	plan_json TEXT, 
	plan_index INTEGER, 
	ai_state VARCHAR(20), 
	next_run_at DATETIME, 
	started_at DATETIME, 
	last_error TEXT, 
	selected_text TEXT, 
	rounds INTEGER, 
	stop_repeat BOOLEAN, 
	chat_group_id INTEGER, 
	inbox_id INTEGER, 
	updated_at DATETIME, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(task_id) REFERENCES tasks (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);
CREATE TABLE logs (
	id INTEGER NOT NULL, 
	device_id INTEGER, 
	assignment_id INTEGER, 
	task_id INTEGER, 
	level VARCHAR(16), 
	message TEXT, 
	account_key VARCHAR(80), 
	action VARCHAR(40), 
	ai_raw TEXT, 
	acked_at DATETIME, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);
CREATE TABLE rate_events (
	id INTEGER NOT NULL, 
	device_id INTEGER NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);
CREATE TABLE chat_groups (
	id INTEGER NOT NULL, 
	campaign_id INTEGER NOT NULL, 
	device_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	sent_count INTEGER, 
	total_sent INTEGER, 
	completed_rounds INTEGER, 
	next_round_at DATETIME, 
	current_name VARCHAR(160), 
	status VARCHAR(20), 
	last_error TEXT, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(campaign_id) REFERENCES campaigns (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);
CREATE TABLE inbox_items (
	id INTEGER NOT NULL, 
	device_id INTEGER NOT NULL, 
	account_key VARCHAR(80), 
	contact VARCHAR(120), 
	event_id VARCHAR(80), 
	text TEXT, 
	kind VARCHAR(20), 
	priority INTEGER, 
	status VARCHAR(20), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);
CREATE TABLE contact_states (
	id INTEGER NOT NULL, 
	device_id INTEGER NOT NULL, 
	account_key VARCHAR(80), 
	contact VARCHAR(120), 
	stage VARCHAR(32), 
	city VARCHAR(64), 
	store_id VARCHAR(64), 
	mode VARCHAR(16), 
	sent_notes TEXT, 
	closed_for_manual BOOLEAN, 
	busy_reply_count INTEGER, 
	followup_sent_count INTEGER, 
	declined BOOLEAN, 
	last_user_at DATETIME, 
	last_error TEXT, 
	updated_at DATETIME, 
	created_at DATETIME, quoted_json TEXT default '', muted integer not null default 0, muted_at text not null default '', muted_source text not null default '', muted_note text not null default '', 
	PRIMARY KEY (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);
CREATE TABLE commands (
	id INTEGER NOT NULL, 
	device_id INTEGER NOT NULL, 
	assignment_id INTEGER, 
	target VARCHAR(20) NOT NULL, 
	action VARCHAR(40) NOT NULL, 
	payload TEXT, 
	status VARCHAR(20), 
	step_index INTEGER, 
	detail TEXT, 
	created_at DATETIME, 
	delivered_at DATETIME, 
	lease_until DATETIME, 
	delivery_count INTEGER, 
	finished_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id), 
	FOREIGN KEY(assignment_id) REFERENCES assignments (id)
);
CREATE TABLE uploads (
	id INTEGER NOT NULL, 
	device_id INTEGER NOT NULL, 
	assignment_id INTEGER NOT NULL, 
	command_id INTEGER, 
	path TEXT NOT NULL, 
	mime VARCHAR(40), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id), 
	FOREIGN KEY(assignment_id) REFERENCES assignments (id)
);
CREATE TABLE content_drafts (
	id INTEGER NOT NULL, 
	platform VARCHAR(20), 
	title VARCHAR(160), 
	body TEXT, 
	keywords VARCHAR(300), 
	music_name VARCHAR(120), 
	material_id INTEGER, 
	media_kind VARCHAR(20), 
	status VARCHAR(20), 
	target_device_id INTEGER, 
	last_error TEXT, 
	updated_at DATETIME, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(material_id) REFERENCES materials (id), 
	FOREIGN KEY(target_device_id) REFERENCES devices (id)
);
CREATE TABLE hid_mm1_receipts(
 draft_id INTEGER PRIMARY KEY,
 command_id INTEGER NOT NULL UNIQUE,
 device_id INTEGER NOT NULL,
 material_id INTEGER NOT NULL
);
CREATE TABLE hid_u2_no_friend(
 assignment_id INTEGER PRIMARY KEY, command_id INTEGER NOT NULL UNIQUE, prior_status TEXT, prior_error TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE hid_u2_review(
 inbox_id INTEGER PRIMARY KEY, reason TEXT NOT NULL, prior_status TEXT, detected TEXT DEFAULT CURRENT_TIMESTAMP,
 decision TEXT DEFAULT '', reviewed TEXT, prior_contact TEXT, prior_text TEXT);
CREATE TABLE hid_u2_turns(
 command_id INTEGER PRIMARY KEY, kept_id INTEGER NOT NULL, original_id INTEGER NOT NULL UNIQUE,
 account_key TEXT,role TEXT,text TEXT,task_id INTEGER,device_id INTEGER,created_at TEXT,contact TEXT,source TEXT, kept_contact TEXT,kept_source TEXT);
CREATE TABLE hid_u2_verify(
 id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, device_id INTEGER NOT NULL, draft_id INTEGER,
 expected TEXT NOT NULL,actual TEXT DEFAULT '',state TEXT NOT NULL,reason TEXT NOT NULL,digest TEXT DEFAULT '',
 started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,finished TEXT);
CREATE TABLE hid_u2_markcheck(
 id INTEGER PRIMARY KEY,device_id INTEGER NOT NULL,model TEXT,width INTEGER,height INTEGER,clip_id INTEGER,tap_id INTEGER,
 matched INTEGER,digest TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(device_id,clip_id,tap_id,digest));
CREATE TABLE hid_u3_paths(tbl text,ref integer,prior text,updated text,digest text,primary key(tbl,ref));
CREATE TABLE hid_u3_dialogue(
        inbox_id integer primary key,original_id integer,account_key text,role text,text text,
        task_id integer,device_id integer,created_at text,contact text,source text,archived text default current_timestamp);
CREATE TABLE hid_u3_repeats(
        inbox_id integer primary key,first_id integer not null,reason text not null,
        detected text default current_timestamp);
CREATE TABLE hid_f18_mute_events(
          id integer primary key autoincrement,
          contact_id integer not null,
          muted integer not null,
          source text not null,
          note text not null default '',
          cancelled_assignments integer not null default 0,
          cancelled_commands integer not null default 0,
          created_at text not null
        );
CREATE INDEX ix_dialogue_account_key ON dialogue (account_key);
CREATE INDEX ix_dialogue_created_at ON dialogue (created_at);
CREATE INDEX ix_devices_account_key ON devices (account_key);
CREATE UNIQUE INDEX ix_devices_phone_token ON devices (phone_token);
CREATE UNIQUE INDEX ix_devices_token ON devices (token);
CREATE INDEX ix_assignments_task_id ON assignments (task_id);
CREATE INDEX ix_assignments_chat_group_id ON assignments (chat_group_id);
CREATE INDEX ix_assignments_inbox_id ON assignments (inbox_id);
CREATE INDEX ix_assignments_next_run_at ON assignments (next_run_at);
CREATE INDEX ix_assignments_status ON assignments (status);
CREATE INDEX ix_assignments_device_id ON assignments (device_id);
CREATE INDEX ix_logs_device_id ON logs (device_id);
CREATE INDEX ix_logs_level ON logs (level);
CREATE INDEX ix_logs_account_key ON logs (account_key);
CREATE INDEX ix_logs_created_at ON logs (created_at);
CREATE INDEX ix_rate_events_device_id ON rate_events (device_id);
CREATE INDEX ix_rate_events_created_at ON rate_events (created_at);
CREATE INDEX ix_chat_groups_device_id ON chat_groups (device_id);
CREATE INDEX ix_chat_groups_status ON chat_groups (status);
CREATE INDEX ix_chat_groups_campaign_id ON chat_groups (campaign_id);
CREATE INDEX ix_inbox_items_device_id ON inbox_items (device_id);
CREATE INDEX ix_inbox_items_created_at ON inbox_items (created_at);
CREATE INDEX ix_inbox_items_status ON inbox_items (status);
CREATE INDEX ix_inbox_items_account_key ON inbox_items (account_key);
CREATE INDEX ix_contact_states_device_id ON contact_states (device_id);
CREATE INDEX ix_contact_states_contact ON contact_states (contact);
CREATE INDEX ix_contact_states_account_key ON contact_states (account_key);
CREATE INDEX ix_commands_device_id ON commands (device_id);
CREATE INDEX ix_commands_status ON commands (status);
CREATE INDEX ix_commands_target ON commands (target);
CREATE INDEX ix_commands_assignment_id ON commands (assignment_id);
CREATE INDEX ix_uploads_device_id ON uploads (device_id);
CREATE INDEX ix_uploads_assignment_id ON uploads (assignment_id);
CREATE INDEX ix_dialogue_contact ON dialogue (contact);
CREATE INDEX ix_content_drafts_platform ON content_drafts (platform);
CREATE INDEX ix_content_drafts_status ON content_drafts (status);
CREATE INDEX ix_content_drafts_created_at ON content_drafts (created_at);
CREATE INDEX hid_u2_delivered ON commands(device_id,finished_at) WHERE action='deliver_text' AND status='done';
CREATE INDEX hid_u2_verify_draft ON hid_u2_verify(draft_id,started);
CREATE INDEX hid_u3_party on inbox_items(device_id,account_key,contact,id);
CREATE INDEX hid_u3_event on inbox_items(device_id,event_id);
CREATE INDEX ix_f18_mute_contact
          on contact_states(device_id,account_key,contact,muted);
CREATE VIEW hid_u2_empty AS
 SELECT a.id aid,c.id cid,a.status prior,a.last_error err
 FROM assignments a JOIN tasks t ON t.id=a.task_id JOIN commands c ON c.assignment_id=a.id AND c.device_id=a.device_id
 WHERE t.type='friends' AND a.status='success' AND c.target='phone' AND c.action='wechat'
 AND c.status='done' AND trim(c.detail)='no_friend'
 AND CASE WHEN json_valid(c.payload) THEN json_extract(c.payload,'$.operation')='accept_friend' ELSE 0 END
 AND coalesce(a.rounds,0)=0
 AND NOT EXISTS(SELECT 1 FROM commands prev WHERE prev.assignment_id=a.id AND prev.id<c.id AND prev.status='done' AND (prev.action='deliver_text' OR (prev.action='wechat' AND coalesce(prev.detail,'')<>'no_friend' AND CASE WHEN json_valid(prev.payload) THEN json_extract(prev.payload,'$.operation')='accept_friend' ELSE 0 END)))
 AND c.id=(SELECT max(id) FROM commands WHERE assignment_id=a.id);
CREATE VIEW hid_u2_pairs AS
 SELECT c.id command_id,late.id kept_id,early.id original_id,early.account_key,early.role,early.text,early.task_id,
 early.device_id,early.created_at,early.contact,early.source,late.contact kept_contact,late.source kept_source
 FROM commands c JOIN assignments a ON a.id=c.assignment_id AND a.device_id=c.device_id
 JOIN tasks t ON t.id=a.task_id AND t.type='private'
 JOIN inbox_items i ON i.id=a.inbox_id AND i.device_id=c.device_id AND length(i.contact)>0
 JOIN dialogue late ON late.device_id=c.device_id AND late.task_id=a.task_id AND late.role='out'
 AND late.account_key=i.account_key AND (coalesce(late.contact,'')='' OR late.contact=i.contact)
 AND c.finished_at BETWEEN datetime(late.created_at,'-1 second') AND datetime(late.created_at,'+2 seconds') AND late.created_at BETWEEN datetime(c.finished_at,'-1 second') AND datetime(c.finished_at,'+2 seconds')
 AND abs(julianday(late.created_at)-julianday(c.finished_at))*86400<0.25
 JOIN dialogue early ON early.role='out' AND early.id<late.id AND early.device_id=late.device_id
 AND early.account_key=late.account_key AND early.task_id=late.task_id AND early.text=late.text
 AND (coalesce(early.contact,'')='' OR early.contact=i.contact)
 AND julianday(early.created_at)>=julianday(a.created_at)-0.05/86400 AND early.created_at<=c.created_at
 AND (julianday(late.created_at)-julianday(early.created_at))*86400 BETWEEN 0.25 AND 90
 WHERE c.action='deliver_text' AND c.status='done' AND length(late.text)>0
 AND CASE WHEN json_valid(c.payload) THEN json_extract(c.payload,'$.text')=late.text ELSE 0 END
 AND NOT EXISTS (SELECT 1 FROM commands other WHERE other.assignment_id=c.assignment_id AND other.action='deliver_text'
 AND other.id<>c.id AND CASE WHEN json_valid(other.payload) THEN json_extract(other.payload,'$.text')=late.text ELSE 0 END)
 AND NOT EXISTS (SELECT 1 FROM dialogue x WHERE x.id<>early.id AND x.id<>late.id AND x.role='out' AND x.device_id=late.device_id
 AND x.task_id=late.task_id AND x.account_key=late.account_key AND x.text=late.text
 AND x.created_at BETWEEN datetime(a.created_at,'-1 second') AND late.created_at)
 AND NOT EXISTS (SELECT 1 FROM hid_u2_turns n WHERE n.command_id=c.id);
CREATE TRIGGER hid_mm1_submission AFTER UPDATE OF status ON content_drafts
WHEN NEW.status='published'
BEGIN
 DELETE FROM hid_mm1_receipts WHERE draft_id=NEW.id;
 INSERT INTO hid_mm1_receipts(draft_id,command_id,device_id,material_id)
 SELECT NEW.id,c.id,c.device_id,NEW.material_id FROM commands c
 WHERE c.id=(SELECT MAX(id) FROM commands)
 AND c.target='phone' AND c.action='push_media' AND c.status='queued'
 AND c.device_id=NEW.target_device_id AND c.assignment_id IS NULL
 AND OLD.status='approved' AND c.created_at >= OLD.updated_at
 AND CASE WHEN json_valid(c.payload) THEN
   CAST(json_extract(c.payload,'$.material_id') AS INTEGER)=NEW.material_id AND
   json_extract(c.payload,'$.filename') GLOB NEW.platform||'_draft_'||NEW.id||'.?*'
 ELSE 0 END;
 UPDATE content_drafts SET
  status=CASE WHEN EXISTS(SELECT 1 FROM hid_mm1_receipts WHERE draft_id=NEW.id)
              THEN 'media_queued' ELSE 'media_unknown' END,
  last_error=CASE WHEN EXISTS(SELECT 1 FROM hid_mm1_receipts WHERE draft_id=NEW.id)
              THEN '' ELSE '无法关联指令，请核对手机和执行队列' END
 WHERE id=NEW.id;
END;
CREATE TRIGGER hid_mm1_receipt AFTER UPDATE OF status ON commands
WHEN NEW.action='push_media' AND NEW.target='phone' AND NEW.status IS NOT OLD.status
BEGIN
 UPDATE content_drafts SET
  status=CASE NEW.status
   WHEN 'queued' THEN 'media_queued' WHEN 'delivered' THEN 'media_delivered'
   WHEN 'done' THEN CASE WHEN trim(NEW.detail) LIKE '已存相册%' THEN 'album_saved' ELSE 'media_done' END
   WHEN 'failed' THEN 'media_failed'
   WHEN 'cancelled' THEN 'media_cancelled' ELSE 'media_unknown' END,
  last_error=CASE WHEN NEW.status='failed' THEN '手机回报失败，请查看执行队列'
                  WHEN NEW.status='cancelled' THEN '指令已取消'
                  ELSE '' END,
  updated_at=strftime('%Y-%m-%d %H:%M:%f','now')
 WHERE id=(SELECT draft_id FROM hid_mm1_receipts
           WHERE command_id=NEW.id AND device_id=NEW.device_id AND material_id=content_drafts.material_id)
 AND target_device_id=NEW.device_id AND status IN ('media_queued','media_delivered');
END;
CREATE TRIGGER hid_mm1_forget AFTER DELETE ON content_drafts
BEGIN DELETE FROM hid_mm1_receipts WHERE draft_id=OLD.id; END;
CREATE TRIGGER hid_mm1_reset AFTER UPDATE OF status,material_id,target_device_id ON content_drafts
WHEN NEW.status IN ('approved','draft','rejected')
BEGIN DELETE FROM hid_mm1_receipts WHERE draft_id=NEW.id; END;
CREATE TRIGGER hid_u2_friend_result AFTER INSERT ON hid_u2_no_friend
BEGIN
 UPDATE assignments SET status='cancelled',last_error='已跳过：手机未发现待通过好友，未执行开场白'
 WHERE id=NEW.assignment_id AND status='success';
END;
CREATE TRIGGER hid_u2_friend_asg AFTER UPDATE OF status ON assignments
WHEN NEW.status='success'
BEGIN
 INSERT OR IGNORE INTO hid_u2_no_friend(assignment_id,command_id,prior_status,prior_error)
 SELECT * FROM hid_u2_empty WHERE aid=NEW.id;
 UPDATE assignments SET status='cancelled',last_error='已跳过：手机未发现待通过好友，未执行开场白'
 WHERE id=NEW.id AND EXISTS(SELECT 1 FROM hid_u2_empty WHERE aid=NEW.id);
END;
CREATE TRIGGER hid_u2_friend_cmd AFTER UPDATE OF status,detail ON commands
WHEN NEW.action='wechat' AND NEW.status='done' AND NEW.detail='no_friend'
BEGIN
 INSERT OR IGNORE INTO hid_u2_no_friend(assignment_id,command_id,prior_status,prior_error)
 SELECT * FROM hid_u2_empty WHERE cid=NEW.id;
 UPDATE assignments SET status='cancelled',last_error='已跳过：手机未发现待通过好友，未执行开场白'
 WHERE id=NEW.assignment_id AND EXISTS(SELECT 1 FROM hid_u2_empty WHERE cid=NEW.id);
END;
CREATE TRIGGER hid_u2_friend_log AFTER INSERT ON logs
WHEN NEW.message='本轮执行完成' AND EXISTS(SELECT 1 FROM hid_u2_no_friend n WHERE n.assignment_id=NEW.assignment_id AND n.command_id=(SELECT max(id) FROM commands WHERE assignment_id=NEW.assignment_id))
BEGIN
 UPDATE logs SET message='已跳过：未发现待通过好友，未执行开场白',action='friend_skip' WHERE id=NEW.id;
END;
CREATE TRIGGER hid_u2_turn_archive AFTER INSERT ON hid_u2_turns
BEGIN
 UPDATE dialogue SET contact=(SELECT i.contact FROM inbox_items i JOIN assignments a ON a.inbox_id=i.id JOIN commands c ON c.assignment_id=a.id WHERE c.id=NEW.command_id),
 source=coalesce(nullif(NEW.source,''),NEW.kept_source) WHERE id=NEW.kept_id;
 DELETE FROM dialogue WHERE id=NEW.original_id AND role='out' AND text=NEW.text AND created_at=NEW.created_at AND device_id=NEW.device_id;
END;
CREATE TRIGGER hid_u2_turn_record AFTER INSERT ON dialogue
WHEN NEW.role='out' AND NEW.task_id IS NOT NULL
BEGIN
 INSERT OR IGNORE INTO hid_u2_turns SELECT * FROM hid_u2_pairs WHERE kept_id=NEW.id;
END;
CREATE TRIGGER hid_u2_turn_cmd AFTER UPDATE OF status ON commands
WHEN NEW.action='deliver_text' AND NEW.status='done'
BEGIN
 INSERT OR IGNORE INTO hid_u2_turns SELECT * FROM hid_u2_pairs WHERE command_id=NEW.id;
END;
CREATE TRIGGER hid_u2_incoming after insert on inbox_items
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
    end;
CREATE TRIGGER hid_u3_requeue after update of status on inbox_items
       when new.status='queued' and exists(select 1 from hid_u2_review where inbox_id=new.id)
       begin update inbox_items set status='manual' where id=new.id; end;
CREATE TRIGGER hid_f18_mute_inbox
        after insert on inbox_items
        when exists(
          select 1 from contact_states s
          where s.device_id=new.device_id and s.account_key is new.account_key
            and s.contact=trim(new.contact) and s.muted=1
        )
        begin
          insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
            values(new.id,'联系人已开启免打扰，禁止主动回复',new.status);
          update inbox_items set status='manual' where id=new.id;
        end;
CREATE TRIGGER hid_f18_mute_assignment
        after insert on assignments
        when new.inbox_id is not null and exists(
          select 1 from inbox_items i join contact_states s
            on s.device_id=i.device_id and s.account_key is i.account_key
           and s.contact=trim(i.contact)
          where i.id=new.inbox_id and s.muted=1
        )
        begin
          insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
            select new.inbox_id,'联系人已开启免打扰，禁止主动回复',i.status
              from inbox_items i where i.id=new.inbox_id;
          update inbox_items set status='manual' where id=new.inbox_id;
          update commands set status='cancelled',detail='联系人免打扰：发送前硬门禁已拦截'
            where assignment_id=new.id and status in ('queued','delivered');
          update assignments set status='cancelled',last_error='联系人已开启免打扰，禁止主动回复'
            where id=new.id;
        end;
CREATE TRIGGER hid_f18_mute_command
        after insert on commands
        when new.assignment_id is not null and exists(
          select 1 from assignments a join inbox_items i on i.id=a.inbox_id
            join contact_states s on s.device_id=i.device_id
           and s.account_key is i.account_key and s.contact=trim(i.contact)
          where a.id=new.assignment_id and s.muted=1
        )
        begin
          update commands set status='cancelled',detail='联系人免打扰：发送前硬门禁已拦截'
            where id=new.id and status in ('queued','delivered');
          update assignments set status='cancelled',last_error='联系人已开启免打扰，禁止主动回复'
            where id=new.assignment_id and status not in ('success','cancelled');
          update inbox_items set status='manual'
            where id=(select inbox_id from assignments where id=new.assignment_id);
        end;
CREATE TRIGGER hid_f18_mute_changed
        after update of muted on contact_states
        when new.muted=1 and old.muted<>1
        begin
          update commands set status='cancelled',detail='联系人免打扰：发送前硬门禁已拦截'
            where status in ('queued','delivered') and assignment_id in(
              select a.id from assignments a join inbox_items i on i.id=a.inbox_id
              where i.device_id=new.device_id and i.account_key is new.account_key
                and trim(i.contact)=new.contact
            );
          update assignments set status='cancelled',last_error='联系人已开启免打扰，禁止主动回复'
            where status not in ('success','cancelled') and inbox_id in(
              select i.id from inbox_items i
              where i.device_id=new.device_id and i.account_key is new.account_key
                and trim(i.contact)=new.contact
            );
          insert or ignore into hid_u2_review(inbox_id,reason,prior_status)
            select i.id,'联系人已开启免打扰，禁止主动回复',i.status from inbox_items i
            where i.device_id=new.device_id and i.account_key is new.account_key
              and trim(i.contact)=new.contact and i.status in ('queued','pending');
          update inbox_items set status='manual'
            where device_id=new.device_id and account_key is new.account_key
              and trim(contact)=new.contact and status in ('queued','pending');
        end;
