"""Offline W32 contract checks. Run only under unittest with the W31 empty fixture."""
import sys,os,sqlite3,unittest,json,time
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).parent)]
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"python_deps"))
import test_wechat_w31 as fixture
import wechat_w32 as wx,wechat_w31 as page,wechat_flow30 as flow

class Cases(fixture.Case):
    def setUp(self):
        super().setUp()
        wx.deploy(self.path);wx.deploy(self.path)
    def pending(self,contact='甲丁'):
        i=self.inbox(contact,'请求添加你为朋友','friend')
        flow.schedule(self.path,lambda *_:(True,''),True,lambda *_:True)
        a=self.one('select assignment from w30_events where inbox_id=?',i)
        self.run_("update assignments set status='running' where id=?",a)
        self.ack(self.cmd('accept_friend',a),'已通过好友并核对会话')
        k=self.cmd('prepare',a,idx=1)
        return i,a,k
    def test_lease(self):
        self.run_("update devices set view_until='2020-01-01 00:00:00.000000' where id=1")
        i,a,k=self.pending()
        self.assertEqual(self.state(k),'w30_hold')
        self.assertTrue(self.one("select (julianday(view_until)-julianday('now'))*86400 between 18 and 25 from devices where id=1"))
        self.assertEqual(self.one('select count(*) from w32_frames'),1)
        img=self.path.parent/'live/1.jpg';img.parent.mkdir()
        flow.Image.new('RGB',(240,480)).save(img)
        with patch.object(flow,'scan',return_value=[dict(text='甲丁',cx=.51,cy=.086)]):
            flow.Observer(self.path).tick(True)
        self.assertEqual(self.state(k),'queued')
        self.assertEqual(self.one("select view_until from devices where id=1"),'2020-01-01 00:00:00.000000')
        self.assertEqual(self.one("select count(*) from w30_greet where assignment=?",a),1)
        self.assertEqual(self.one('select count(*) from w32_frames'),0)
    def test_no_frame_stops(self):
        i,a,k=self.pending()
        self.run_("update commands set created_at=datetime('now','-40 seconds') where id=?",k)
        flow.Observer(self.path).tick(True)
        self.assertEqual(self.state(k),'cancelled')
        self.assertEqual(self.one('select count(*) from w32_frames'),0)
        self.assertEqual(self.one('select state from w30_events where inbox_id=?',i),'stopped')
    def test_bare_notice_cannot_authorize(self):
        i,a,k=self.pending('新的朋友')
        flow.Observer(self.path).release(dict(id=k,assignment=a,device=1,account='account-1',name='新的朋友'),'陌生人')
        self.assertEqual(self.state(k),'cancelled')
        self.assertEqual(self.one('select count(*) from w30_greet where assignment=?',a),0)
    def test_preview_preserved(self):
        self.run_("update devices set view_until='2099-08-01 11:00:00' where id=1")
        i,a,k=self.pending()
        self.run_("update commands set status='cancelled' where id=?",k)
        self.assertEqual(self.one('select view_until from devices where id=1'),'2099-08-01 11:00:00')
    def test_mute(self):
        self.know('甲丁');i,a,k=self.pending()
        self.run_("update contact_states set muted=1 where contact='甲丁'")
        self.assertEqual(self.state(k),'cancelled')
        self.assertEqual(self.one('select count(*) from w32_frames'),0)
    def test_already_messaged(self):
        i,a,k=self.pending()
        self.know('甲丁');self.inbox('甲丁','你好')
        flow.Observer(self.path).release(dict(id=k,assignment=a,device=1,account='account-1',name='甲丁'),'甲丁')
        self.assertEqual(self.state(k),'cancelled')
    def test_expiry_visible(self):
        i=self.inbox('甲丁','请求添加你为朋友','friend')
        self.run_("update w30_events set created=datetime('now','-45 minutes') where inbox_id=?",i)
        flow.schedule(self.path,lambda *_:(True,''),True,lambda *_:True)
        self.assertTrue(any(r['detail']==str(i)+':expired' for r in page.status(self.path)['log']))
    def race(self,act):
        self.know();self.finish();i=self.inbox();k=self.cmd('open_inbox',self.job(i))
        self.tick();self.ack(self.check(),page.HOME)
        if act=='manual':self.run_("update devices set control_mode='manual' where id=1")
        if act=='paused':self.run_("update settings set value='{\"active_platform\":\"paused\"}' where key='platform_gate'")
        self.tick(act!='paused')
        self.assertEqual(self.state(k),'queued' if act=='auto' else 'cancelled')
    def test_manual(self):self.race('manual')
    def test_paused(self):self.race('paused')
    def test_auto(self):self.race('auto')
    def test_rollback(self):
        wx.rollback(self.c)
        self.assertFalse(self.one("select 1 from sqlite_master where name like 'w32_%'"))
        self.assertEqual(self.one('pragma quick_check'),'ok')
