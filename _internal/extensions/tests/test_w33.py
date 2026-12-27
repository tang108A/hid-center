"""Offline 1209 reception checks with synthetic identities and simulated receipts."""
import sys,json
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[3]/'python_deps'),str(Path(__file__).resolve().parents[1]),str(Path(__file__).parent)]
import test_wechat_w31 as fixture
import wechat_w33 as wx

class Reception(fixture.Case):
    def setUp(self):
        super().setUp()
        wx.deploy(self.path)
        wx.deploy(self.path)
        self.who=self.know()
        config=dict(enabled=True,ai_natural_chat=True,
            stores=[dict(city='深圳',name='深圳宝安甲店'),dict(city='深圳',name='深圳福永乙店')],
            city_notes=[dict(city='深圳',keywords=['深圳','宝安'],notes=['深圳宝安甲']),
                        dict(city='深圳',keywords=['深圳','福永'],notes=['深圳福永乙'])])
        self.run_("insert into settings(key,value) values('recruiting',?)",json.dumps(config,ensure_ascii=False))

    def phone(self,operation,title='',idx=1):
        payload=dict(operation=operation,account_key='account-1',text=title)
        return self.run_("""insert into commands(device_id,assignment_id,target,action,payload,status,step_index,detail,delivery_count,created_at)
        values(1,?,'phone','wechat',?,'queued',?,'',0,current_timestamp)""",self.a,json.dumps(payload,ensure_ascii=False),idx)

    def open_turn(self,text='深圳有哪些店'):
        i=self.inbox(text=text)
        self.run_("update inbox_items set status='doing' where id=?",i)
        self.first=dict(op='wechat',operation='open_inbox',contact='甲',event_id=self.one("select event_id from inbox_items where id=?",i))
        t=json.dumps([self.first,dict(op='ai',prompt=wx.OLD+'通知原文：'+text)])
        self.a=self.run_("""insert into assignments(task_id,device_id,inbox_id,plan_template,plan_json,status,plan_index,created_at)
            values(1,1,?,?,?,'scheduled',0,current_timestamp)""",i,t,t)
        self.run_("update assignments set status='running',plan_index=1 where id=?",self.a)
        self.ack(self.phone('open_inbox',idx=0),'已核对私信会话')
        self.assertEqual(self.one('select count(*) from w33_round'),1)

    def plan(self,reply,note=False,source='AI 直答'):
        p=[self.first]
        if note:p.append(dict(op='wechat',operation='send_note',text='深圳宝安甲'))
        if reply:p.extend([dict(op='wechat',operation='prepare'),dict(op='deliver_text',source=source,text=reply),
            dict(op='wechat',operation='restore_focus'),dict(op='hid_paste'),dict(op='wechat',operation='send_text',text=reply)])
        self.run_("update assignments set plan_json=?,ai_state='done' where id=?",json.dumps(p,ensure_ascii=False),self.a)
        return json.loads(self.one('select plan_json from assignments where id=?',self.a))

    def sent(self):
        return json.loads(self.one('select sent_notes from contact_states where id=?',self.who) or '[]')

    def test_both_prompt_fields(self):
        self.open_turn()
        for col in ('plan_template','plan_json'):
            p=self.one('select '+col+' from assignments where id=?',self.a)
            self.assertIn('1209 接待口径',p)
            self.assertNotIn(wx.OLD,p)

    def test_keep_valid(self):
        self.open_turn('深圳还招人吗')
        self.assertEqual(self.plan('招的，你在哪个区？')[2]['text'],'招的，你在哪个区？')

    def test_no_unrequested_note(self):
        self.open_turn('你好，深圳还招人吗')
        p=self.plan('招的，福永这边还要人，你几个人？',True)
        self.assertEqual(len(p),6)
        self.assertEqual(p[2]['text'],p[5]['text'])
        self.assertNotIn('福永',p[2]['text'])

    def test_recall_city(self):
        i=self.inbox(text='深圳招人吗')
        self.run_("update inbox_items set status='done' where id=?",i)
        self.open_turn('有哪里的呢？')
        p=self.plan('这几家你先看下')
        self.assertIn('宝安',p[2]['text'])
        self.assertIn('福永',p[2]['text'])

    def test_unknown_city(self):
        self.open_turn('有哪里的呢？')
        self.assertIn('哪个城市',self.plan('刚发你')[2]['text'])

    def test_empty_ai_no_fallback_note(self):
        self.open_turn()
        self.assertEqual(len(self.plan('',True)),1)

    def test_silence(self):
        self.open_turn()
        self.assertEqual(len(self.plan('')),1)

    def test_approved_note_only(self):
        self.open_turn()
        self.assertEqual(len(self.plan('福永这边，看看',True)),2)

    def test_mismatched_location(self):
        self.open_turn('深圳福永有哪些店')
        self.plan('你想了解哪家？',True)
        self.assertEqual(self.state(self.phone('send_note','深圳宝安甲')),'cancelled')

    def test_confirm_only(self):
        self.open_turn()
        self.run_("update contact_states set sent_notes=? where id=?",json.dumps(['深圳宝安甲']),self.who)
        self.assertEqual(self.sent(),[])
        self.plan('看下这家',True)
        self.ack(self.phone('send_note','深圳宝安甲'),'已从微信收藏发送笔记')
        self.assertEqual(self.sent(),['深圳宝安甲'])
        self.assertEqual(self.state(self.phone('send_note','深圳宝安甲',2)),'cancelled')

    def test_failure(self):
        self.open_turn()
        self.plan('看下这家',True)
        self.run_("update contact_states set sent_notes=? where id=?",json.dumps(['深圳宝安甲']),self.who)
        self.ack(self.phone('send_note','深圳宝安甲'),'核验失败','failed')
        self.assertEqual(self.sent(),[])

    def test_rollback(self):
        wx.rollback(self.c)
        self.assertEqual(self.one("select count(*) from sqlite_master where name like 'w33_%'"),0)
        self.assertTrue(self.one("select 1 from sqlite_master where name='w32_locations'"))
