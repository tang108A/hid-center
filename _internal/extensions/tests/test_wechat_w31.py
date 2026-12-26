"""W31 work order, replayed offline on an empty copy of the table structure. No phone, no AI, nothing is sent."""
import contextlib,io,json,sqlite3,sys,tempfile,time,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'_internal/extensions'))
import wechat_flow30 as w30,wechat_w31 as w31,w30_regression
NOTICE='我通过了你的朋友验证请求，现在我们可以开始聊天了'

def blank(path):
    c=sqlite3.connect(path);c.executescript((Path(__file__).with_name('wechat_schema.sql')).read_text('utf8'))
    for i in (1,2,3):
        c.execute("""insert into devices(id,name,token,phone_token,enabled,control_mode,account_key,account_name,screen_w,screen_h,phone_last_seen,esp_last_seen)
            values(?,?,?,?,1,?,?,?,1080,2400,datetime('now','+1 hour'),datetime('now','+1 hour'))""",(i,f'{i}号机',f't{i}',f'p{i}','auto' if i<3 else 'manual',f'account-{i}',f'账号{i}'))
    c.execute("""insert into settings(key,value) values('platform_gate','{"active_platform":"wechat"}')""")
    for i,(kind,text) in enumerate((('private',''),('text','你好'),('friends','你好，很高兴认识你'),('broadcast','')),1):
        c.execute("insert into tasks(id,title,type,content,status,repeat) values(?,?,?,?,'active',0)",(i,kind,kind,text))
    c.commit();c.close()

class Case(unittest.TestCase):
    def setUp(self):
        box=tempfile.TemporaryDirectory();self.addCleanup(box.cleanup);self.path=Path(box.name)/'app.db';blank(self.path)
        w30.install(self.path,dict(enabled=True,listen_codes=True,devices=[]));w31.install(self.path)
        self.c=w31.connect(self.path);self.c.isolation_level=None;self.addCleanup(self.c.close)
    def one(self,s,*a):r=self.c.execute(s,a).fetchone();return r[0] if r else None
    def run_(self,s,*a):return self.c.execute(s,a).lastrowid
    def inbox(self,name='甲',text='你好',kind='text',dev=1):
        return self.run_("insert into inbox_items(device_id,account_key,contact,event_id,text,kind,status,priority,created_at) values(?,?,?,hex(randomblob(9)),?,?,'queued',0,strftime('%Y-%m-%d %H:%M:%f','now'))",dev,f'account-{dev}',name,text,kind)
    def know(self,name='甲',dev=1,muted=0):
        return self.run_("insert into contact_states(device_id,account_key,contact,muted) values(?,?,?,?)",dev,f'account-{dev}',name,muted)
    def job(self,inbox=None,dev=1,task=1,group=None):
        if inbox:self.run_("update inbox_items set status='doing' where id=?",inbox)
        return self.run_("insert into assignments(task_id,device_id,inbox_id,chat_group_id,status,created_at) values(?,?,?,?,'running',current_timestamp)",task,dev,inbox,group)
    def cmd(self,op,asg=None,dev=1,action='wechat',target='phone',idx=0):
        return self.run_("insert into commands(device_id,assignment_id,target,action,payload,status,step_index,detail,delivery_count,created_at) values(?,?,?,?,?,'queued',?,'',0,strftime('%Y-%m-%d %H:%M:%f','now'))",dev,asg,target,action,json.dumps(dict(operation=op)),idx)
    def ack(self,i,detail='ok',status='done'):self.run_("update commands set delivery_count=1,delivered_at=current_timestamp,status=?,detail=? where id=?",status,detail,i)
    def state(self,i,t='commands'):return self.one(f'select status from {t} where id=?',i)
    def page(self,dev=1):return self.one('select state from w31_page where device=?',dev)
    def check(self,dev=1):return self.one("select max(id) from commands where device_id=? and json_extract(payload,'$.operation')='scroll_home_top' and status in ('queued','delivered')",dev)
    def tick(self,active=True):w31.tick(self.path,active)
    def opened(self):return self.one("select count(*) from commands where json_extract(payload,'$.operation')='open_inbox' and status in ('queued','delivered','done')")
    def finish(self,dev=1):
        a=self.job(dev=dev);self.ack(self.cmd('send_text',a,dev));self.run_("update assignments set status='success' where id=?",a);return a

class Inbox(Case):
    def test_a01_silent_dnd_blocked_only_recorded(self):
        for action,note in (('silent','消息免打扰'),('blocked','加入黑名单')):
            with self.subTest(action):
                i=self.inbox(action);self.assertEqual(self.state(i,'inbox_items'),'manual')
                w31.decide(self.path,i,action);self.assertEqual(self.state(i,'inbox_items'),'skipped')
                self.assertEqual(self.one('select muted_note from contact_states where contact=?',action),note)
                j=self.inbox(action,'在吗');self.assertEqual(self.state(j,'inbox_items'),'skipped')
                a=self.job(j);self.assertEqual(self.state(a,'assignments'),'cancelled');self.assertEqual(self.state(self.cmd('open_inbox',a)),'cancelled')
        self.assertEqual(self.opened(),0)
    def test_a02_first_contact_waits_then_recovers(self):
        i=self.inbox('新人');self.assertEqual(self.state(i,'inbox_items'),'manual')
        self.assertEqual([x['id'] for x in w31.status(self.path)['first']],[i])
        w31.decide(self.path,i,'allow');self.assertEqual(self.state(i,'inbox_items'),'manual')
        self.assertEqual(self.state(self.inbox('新人','还在吗'),'inbox_items'),'queued')
        self.assertEqual(self.state(self.inbox('新人',dev=2),'inbox_items'),'manual','同名不同账号不能套用')
        self.assertEqual(w31.status(self.path)['first'][0]['device_id'],2)
    def test_first_contact_switch(self):
        self.run_("insert into w31_config values('first_contact','open')");self.assertEqual(self.state(self.inbox('新人'),'inbox_items'),'queued')
    def test_a03_system_notice_is_never_a_message(self):
        self.know()
        for text in (NOTICE,NOTICE[:-4]+'…','你已添加了甲，以上是打招呼的消息。','可添加为朋友','甲开启了朋友验证，你还不是他（她）朋友。请先发送朋友验证请求','消息已发出，但被对方拒收了。'):
            for _ in (1,2):
                i=self.inbox('甲',text);self.assertEqual(self.state(i,'inbox_items'),'skipped',text)
                self.assertEqual(self.state(self.job(i),'assignments'),'cancelled')
        for text in ('你好','我通过了面试','你朋友可添加为朋友吗','通过了吗'):self.assertEqual(self.state(self.inbox('甲',text),'inbox_items'),'queued',text)
        self.assertEqual(self.one("select count(*) from hid_u2_review where coalesce(decision,'')=''"),0)
    def test_replay_of_991(self):
        i=self.inbox('联系人A',NOTICE);a=self.job(i);k=self.cmd('open_inbox',a)
        self.assertEqual((self.state(i,'inbox_items'),self.state(a,'assignments'),self.state(k)),('skipped','cancelled','cancelled'))
    def test_a04_silenced_while_waiting_and_not_replayed(self):
        c=self.know();self.finish();i=self.inbox();a=self.job(i);k=self.cmd('open_inbox',a);self.assertEqual(self.state(k),'w31_hold')
        self.run_('update contact_states set muted=1 where id=?',c)
        self.assertEqual((self.state(k),self.state(a,'assignments'),self.state(i,'inbox_items')),('cancelled','cancelled','skipped'))
        self.run_('update contact_states set muted=0 where id=?',c);self.tick();self.assertEqual(self.state(k),'cancelled');self.assertEqual(self.state(i,'inbox_items'),'skipped')
    def test_a04_group_code_stops_reply(self):
        self.know();self.finish();i=self.inbox();a=self.job(i);k=self.cmd('open_inbox',a);self.inbox(text='8877进群')
        self.assertEqual((self.state(k),self.state(a,'assignments')),('cancelled','cancelled'))
    def test_unclear_contact_cannot_be_filed(self):
        with self.assertRaises(ValueError):w31.decide(self.path,self.inbox('微信'),'allow')
        i=self.inbox('乙');self.run_("update inbox_items set account_key='' where id=?",i)
        with self.assertRaises(ValueError):w31.decide(self.path,i,'silent')

class Home(Case):
    def setUp(self):super().setUp();self.know()
    def test_a05_key_receipt_is_not_a_home_page(self):
        b=self.cmd('',action='hid_back',target='esp32');self.ack(b,'USB Escape sent');self.assertEqual(self.page(),'unconfirmed')
        self.assertFalse(w31.home(self.path,1));self.tick();k=self.check();self.assertTrue(k)
        self.ack(k,'ok');self.tick();self.assertEqual(self.page(),'unconfirmed','没有页面内容的回执不算')
    def test_a06_message_after_batch_waits_for_home(self):
        self.finish();i=self.inbox();a=self.job(i);k=self.cmd('open_inbox',a);self.assertEqual(self.state(k),'w31_hold')
        self.tick();self.tick();h=self.check();self.assertEqual(self.one("select count(*) from commands where json_extract(payload,'$.operation')='scroll_home_top'"),1)
        self.assertEqual(json.loads(self.one('select payload from commands where id=?',h))['account_key'],'account-1')
        self.ack(h,w31.HOME);self.tick();self.assertEqual((self.page(),self.state(k)),('home','queued'))
        self.assertEqual(self.one("select count(*) from w31_log where event='home'"),1)
    def test_unknown_page_pauses_device_only(self):
        self.know(dev=2);self.finish();i=self.inbox();a=self.job(i);k=self.cmd('open_inbox',a)
        for _ in range(w31.TRIES):
            self.run_("update w31_page set next_at=''");self.tick();self.ack(self.check(),'未识别微信首页','failed');self.tick()
        self.assertEqual(self.page(),'stuck');self.assertEqual((self.state(k),self.state(i,'inbox_items')),('cancelled','manual'))
        self.run_("update w31_page set next_at=''");self.tick();self.assertIsNone(self.check(),'暂停后不再碰手机')
        j=self.inbox();b=self.job(j);self.assertEqual(self.state(self.cmd('open_inbox',b)),'cancelled');self.assertEqual(self.state(j,'inbox_items'),'manual')
        self.assertEqual(self.state(self.cmd('open_inbox',self.job(self.inbox(dev=2),2),2)),'queued')
        self.assertIn('暂停',w31.status(self.path)['devices'][0]['alert'])
        w31.recheck(self.path,1);self.tick();self.ack(self.check(),w31.HOME);self.assertEqual(self.page(),'home')
    def test_no_key_is_ever_added(self):
        self.finish();n=self.one('select max(id) from commands')
        for _ in range(4):
            self.run_("update w31_page set next_at=''");self.tick();k=self.check()
            if k:self.ack(k,'未识别微信首页','failed')
        self.assertEqual([tuple(r) for r in self.c.execute("select distinct action,json_extract(payload,'$.operation') from commands where id>?",(n,))],[('wechat','scroll_home_top')])
    def test_manual_takeover_and_closed_gate_leave_phone_alone(self):
        self.finish();self.run_("update devices set control_mode='manual' where id=1");self.tick();self.assertIsNone(self.check())
        self.run_("update devices set control_mode='auto' where id=1");self.tick(False);self.assertIsNone(self.check())
        self.tick();k=self.check();self.run_("update devices set control_mode='manual' where id=1");self.tick();self.assertEqual(self.state(k),'cancelled')
    def test_stale_home_receipt_does_not_count(self):
        k=self.cmd('scroll_home_top');time.sleep(.01);self.finish();self.ack(k,w31.HOME);self.assertEqual(self.page(),'unconfirmed')
    def test_hold_never_outlives_the_service(self):
        self.finish();self.run_("update w31_alive set at=datetime('now','-60 seconds')")
        self.assertEqual(self.state(self.cmd('open_inbox',self.job(self.inbox()))),'queued')
    def test_hold_times_out(self):
        self.finish();i=self.inbox();k=self.cmd('open_inbox',self.job(i));self.run_("update commands set created_at=datetime('now','-200 seconds') where id=?",k)
        self.tick();self.assertEqual((self.state(k),self.state(i,'inbox_items')),('cancelled','manual'))
    def test_restart_needs_new_proof_and_frees_holds(self):
        self.finish();self.tick();self.ack(self.check(),w31.HOME);self.assertEqual(self.page(),'home')
        w31.install(self.path);self.assertEqual(self.page(),'unconfirmed')
        i=self.inbox();k=self.cmd('open_inbox',self.job(i));w31.install(self.path);self.assertEqual((self.state(k),self.state(i,'inbox_items')),('cancelled','manual'))
    def test_uninstall_restores_w30(self):
        self.finish();i=self.inbox();k=self.cmd('open_inbox',self.job(i));w31.uninstall(self.path)
        self.assertEqual(self.state(k),'cancelled');self.assertEqual(self.one("select count(*) from sqlite_master where type='trigger' and name like 'w31%'"),0)
        self.assertEqual(self.state(self.inbox('没见过的人'),'inbox_items'),'queued')

class Batch(Case):
    def batch(self,dev):
        p=self.one('select max(id) from campaigns') or self.run_("insert into campaigns(title,status,created_at) values('试发','active',current_timestamp)")
        g=self.run_("insert into chat_groups(campaign_id,device_id,name,status,sent_count,total_sent) values(?,?,'目录','running',0,0)",p,dev)
        return g,self.job(dev=dev,task=4,group=g)
    def test_replay_of_batch_22_two_devices(self):
        (g1,a1),(g2,a2)=self.batch(1),self.batch(2)
        self.ack(self.cmd('directory_next',a1),'directory_end');self.run_("update chat_groups set status='sent',total_sent=211 where id=?",g1);self.run_("update assignments set status='success' where id=?",a1)
        k=self.cmd('directory_next',a2,2);self.run_("update commands set status='cancelled' where id=?",k)
        self.run_("update assignments set status='failed',last_error='多次投递仍无回执' where id=?",a2);self.run_("update chat_groups set status='failed',last_error='多次投递仍无回执' where id=?",g2)
        for t,i in (('assignments',a2),('chat_groups',g2)):self.assertEqual(self.one(f'select last_error from {t} where id=?',i),w31.UNCLAIMED)
        one,two=w31.status(self.path)['batches'][0]['devices']
        self.assertEqual((one['sent'],one['status'],one['why']),(211,'sent',''));self.assertEqual((two['sent'],two['step'],two['why']),(0,'directory_next','未领取，手机没有执行'))
        self.tick();self.assertEqual(self.one("select count(*) from chat_groups"),2);self.assertEqual(self.state(k),'cancelled')
    def test_b02_claimed_without_receipt_is_unknown(self):
        g,a=self.batch(1);k=self.cmd('send_text',a);self.run_("update commands set delivery_count=1,status='cancelled' where id=?",k)
        self.run_("update assignments set status='failed',last_error='多次投递仍无回执' where id=?",a);self.assertEqual(self.one('select last_error from assignments where id=?',a),w31.UNKNOWN)
        self.assertEqual(w31.explain(dict(status='failed',detail='微信未处于前台',delivery_count=1)),'设备明确报告失败')
    def test_b01_heartbeat_without_claiming_raises_alert(self):
        k=self.cmd('scroll_home_top');self.assertEqual(w31.status(self.path)['devices'][0]['alert'],'')
        self.run_("update commands set created_at=datetime('now','-40 seconds') where id=?",k);self.assertIn('没人领取',w31.status(self.path)['devices'][0]['alert'])
    def test_unclaimed_home_check_expires(self):
        self.finish();self.tick();k=self.check()
        self.run_("update commands set created_at=datetime('now','-170 seconds') where id=?",k);self.tick()
        self.assertEqual((self.state(k),self.page()),('queued','unconfirmed'),'手机冷却期间不能误判')
        self.run_("update commands set created_at=datetime('now','-210 seconds') where id=?",k);self.tick()
        self.assertEqual((self.state(k),self.page()),('cancelled','stuck'));self.assertEqual(self.one('select reason from w31_page'),w31.UNCLAIMED)
    def test_phone_166_system_kind_is_not_a_message(self):
        self.know();i=self.inbox('甲',NOTICE,'unknown');self.assertEqual(self.state(i,'inbox_items'),'skipped')
        self.assertEqual(self.state(self.cmd('open_inbox',self.job(i))),'cancelled')
    def test_no_chat_opened_while_batch_runs(self):
        self.know();g,a=self.batch(1);self.cmd('directory_next',a);i=self.inbox();k=self.cmd('open_inbox',self.job(i))
        self.assertEqual((self.state(k),self.state(i,'inbox_items')),('cancelled','manual'));self.assertEqual(self.state(a,'assignments'),'running')

class Friend(Case):
    def friend(self,minutes=0):
        i=self.inbox('新的朋友','请求添加你为朋友','friend')
        if minutes:self.run_("update w30_events set created=datetime('now',?) where inbox_id=?",f'-{minutes} minutes',i)
        return i
    def plan(self):w30.schedule(self.path,lambda d:(True,''),True,lambda d:w31.home(self.path,d))
    def test_waits_for_home_after_batch(self):
        i=self.friend();self.finish();self.plan();self.assertEqual(self.one('select state from w30_events where inbox_id=?',i),'new')
        self.tick();self.ack(self.check(),w31.HOME);self.plan();self.assertEqual(self.one('select state from w30_events where inbox_id=?',i),'checking')
    def test_expired_has_its_own_state(self):
        i=self.friend(45);self.plan();self.assertEqual(self.one('select state from w30_events where inbox_id=?',i),'expired')
    def test_replay_of_425_no_frame_no_greeting_then_home_check(self):
        self.friend();self.plan();a=self.one("select assignment from w30_events where kind='friend'");self.run_("update assignments set status='running' where id=?",a)
        self.ack(self.cmd('accept_friend',a),'已通过好友并核对会话');k=self.cmd('prepare',a,idx=1);self.assertEqual(self.state(k),'w30_hold')
        self.run_("update commands set created_at=datetime('now','-40 seconds') where id=?",k);w30.Observer(self.path).tick(True)
        self.assertEqual(self.state(k),'cancelled');self.assertIn('没有拿到新画面',self.one('select last_error from assignments where id=?',a));self.assertEqual(self.page(),'unconfirmed')
        self.tick();self.ack(self.check(),w31.HOME);f=w31.status(self.path)['friends'][0]
        self.assertEqual((f['accepted'],f['greeting'],f['home']),('已通过','未发送','已回首页'))
        self.assertEqual(self.one("select count(*) from commands where json_extract(payload,'$.operation')='accept_friend'"),1)

class Upgrade(unittest.TestCase):
    def test_w30_regression_still_passes(self):
        with tempfile.TemporaryDirectory() as box:
            p=Path(box)/'app.db';blank(p);c=sqlite3.connect(p);c.execute("""update settings set value='{"active_platform":"paused"}'""");c.commit();c.close()
            with contextlib.redirect_stdout(io.StringIO()) as out:w30_regression.run(p)
            self.assertEqual(out.getvalue().count('PASS'),3)
    def test_install_twice_and_integrity(self):
        with tempfile.TemporaryDirectory() as box:
            p=Path(box)/'app.db';blank(p)
            for _ in (1,2):w30.install(p,{});w31.install(p)
            c=w31.connect(p);self.assertEqual(c.execute('pragma integrity_check').fetchone()[0],'ok')
            self.assertEqual(c.execute("select count(*) from sqlite_master where type='trigger' and name like 'w31%'").fetchone()[0],len(w31.triggers()));c.close()

if __name__=='__main__':unittest.main()
