"""Integration regression, pass a disposable app.db snapshot. No live devices."""
import os,sys,sqlite3,json,tempfile,shutil
from pathlib import Path
import wechat_flow30 as w
from PIL import Image,ImageDraw
def run(snapshot):
 with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'app.db'
    shutil.copyfile(snapshot,path)
    cfg=dict(enabled=True,listen_codes=True,devices=[2])
    w.install(path,cfg);w.install(path,cfg)
    c=w.connect(path)
    def sql(x,*args):return c.execute(x,args)
    def one(x,*args):return sql(x,*args).fetchone()[0]
    def inbox(name='试甲',text='8877进群',kind='text',dev=2):
        i=sql("insert into inbox_items(device_id,account_key,contact,event_id,text,kind,status,created_at) values(?,?,?,hex(randomblob(10)),?,?,'queued',CURRENT_TIMESTAMP)",dev,'account-'+str(dev),name,text,kind).lastrowid;c.commit();return i
    def cmd(op='join_group_card',who='试甲',wid=501,aid=None,step=0):
        i=sql("insert into commands(device_id,assignment_id,target,action,payload,status,step_index,created_at,delivery_count) values(2,?,'phone','wechat',?,'queued',?,CURRENT_TIMESTAMP,0)",aid,json.dumps(dict(operation=op,contact=who,workflow_id=wid)),step).lastrowid;c.commit();return i
    def result(i,msg):sql("update commands set status='done',detail=? where id=?",msg,i);c.commit()
    def state(i):return one("select status from commands where id=?",i)
    def status(i):return one("select status from inbox_items where id=?",i)
    assert one("select count(*) from w30_events where kind='friend'")==0
    assert status(inbox('试暂停'))=='skipped'
    sql("update settings set value=? where key='platform_gate'",'{"active_platform":"wechat"}')
    sql("update devices set control_mode='auto' where id in (1,2)");c.commit()
    assert status(inbox('试甲','你好'))=='queued'
    assert status(inbox('试甲','8877进群吗'))=='skipped'
    assert status(inbox('试甲','8877进群','group'))!='skipped'
    a=inbox();assert status(a)=='skipped'
    b=inbox('试甲','8877 进群');assert status(b)=='skipped'
    inbox('试乙');inbox('试丙');inbox('设备外',dev=1)
    made=[]
    def create(dev,name,src,paused):made.append(dict(device_id=dev,contact=name,source_inbox_id=src,id=501+len(made)));return made[-1]['id']
    def poll():w.group_events(path,cfg,create,True)
    poll();poll();assert len(made)==3,made
    for t,res,expected in zip(made,['joined:ok','already:ok','未确认'],['joined','already','unknown']):
        assert w.group_ready(path,cfg,t,True)
        assert not w.group_ready(path,cfg,t,True)
        k=cmd(who=t['contact'],wid=t['id'])
        assert state(k)=='queued'
        result(k,res)
        assert one("select state from w30_groups where command=?",k)==expected
        assert state(cmd(who=t['contact'],wid=t['id']))=='cancelled'
        inbox(t['contact']);poll()
        assert len(made)==3
    assert state(cmd(wid=992))=='cancelled'
    aid=sql("insert into assignments(task_id,device_id,inbox_id,status) values(2,2,?,'scheduled')",a).lastrowid
    assert one("select status from assignments where id=?",aid)=='cancelled'
    assert state(cmd('send_text',aid=aid))=='cancelled'
    print('PASS code / ordinary / group / pause / scope / receipt / duplicate / AI exclusion')
    obs=w.Observer(path)
    sql("insert into contact_states(device_id,account_key,contact,muted) values(2,'account-2','试丁',0)")
    z=inbox('试丁','普通来信')
    obs.check(2,'account-2','试丁',100,'')
    obs.check(2,'account-2','',101,'消息免打扰')
    assert status(z)=='queued'
    obs.check(2,'account-2','',104,'消息免打扰')
    assert status(z)=='skipped'
    assert status(inbox('试丁','你好'))=='skipped'
    assert status(inbox('试丁'))=='skipped'
    poll();assert len(made)==3
    pic=Image.new('RGB',(480,920),'white')
    rows=[dict(text='聊天信息',cx=.5,cy=.07,x=.4),dict(text='消息免打扰',x=.1,cx=.2,cy=.5),dict(text='置顶聊天',x=.1,cx=.2,cy=.6)]
    assert not w.switch(rows,pic)
    ImageDraw.Draw(pic).rectangle((414,449,456,470),fill=(7,194,96))
    assert w.switch(rows,pic)=='消息免打扰'
    assert not w.switch(rows[1:],pic)
    print('PASS mute / history / no pending / two frames / non-WeChat page')
    def friend(msg='已通过好友并核对会话',name='试戊'):
        i=inbox('新的朋友','请求添加你为朋友','friend')
        w.schedule(path,lambda dev:(True,''),True)
        aid=one('select assignment from w30_events where inbox_id=?',i)
        assert aid
        sql("update assignments set status='running' where id=?",aid)
        k=cmd('accept_friend',aid=aid);assert state(k)=='queued'
        result(k,msg)
        k=cmd('prepare',aid=aid,step=1)
        if msg=='已通过好友并核对会话':
            assert state(k)=='w30_hold',state(k)
            r=sql('select w.*,? id from w30_events w where assignment=?',k,aid).fetchone()
            obs.release(r,name)
        if state(k)=='queued':
            result(k,'ok')
            k=cmd('send_text',aid=aid,step=5)
            assert state(k)=='queued'
            result(k,'ok')
            assert state(cmd('send_text',aid=aid,step=5))=='cancelled'
            return True
        assert state(k)=='cancelled'
        return False
    assert not friend('no_friend')
    assert not friend('ok')
    assert friend()
    assert not friend()
    assert not friend(name='试丁')
    assert one('select count(*) from w30_greet')==1
    print('PASS friend / exact phone result / verified identity / mute / no replay')
    assert one('pragma integrity_check')=='ok'
    c.close()
if __name__=='__main__':run(sys.argv[1])
