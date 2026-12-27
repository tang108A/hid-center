"""F26 local-only contracts. No connections to a live phone or publishing platform."""
import unittest,sys,json,io,sqlite3,tempfile,hashlib,datetime as dt
from pathlib import Path
from unittest.mock import Mock,patch
from contextlib import closing
from PIL import Image,ImageOps,ImageDraw
from fastapi import HTTPException
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'_internal/extensions'),str(ROOT/'python_deps')]
import line_script26 as script,line_delivery26 as gate,frame_checks as fc,line_agents,line_api
import xhs_executor as executor, u2_verify as verifier,story_api as a

def row(text,x=.2,y=.89):
    return dict(text=text,x=x,y=y)
def snap():
    return dict(platform='xhs',material_ids=[5],image_tags=[dict(text='身高 165 琴',x=.51,y=.6,material_id=5),dict(text='兴趣 摄影',x=.18,y=.33,material_id=5)])
def test_runner():
    obj=executor.XhsExecutor.__new__(executor.XhsExecutor)
    obj.snapshot=snap();obj.guard=Mock();obj.session=Mock();obj.prefix='/mock/';obj.device_id=1
    obj.wait_command=Mock();obj.click_row=Mock(return_value={'id':1});obj.phone=Mock(return_value={'id':2})
    obj.tag_ok=False
    return obj
class Contracts(unittest.TestCase):
    def test_forms_and_timing(self):
        for board in script.SEEDS:
            pool=script.candidates(board)
            self.assertEqual({x['direction']['form'] for x in pool},set(script.FORMS))
            self.assertGreater(len({x['direction']['seconds'] for x in pool}),1)
            for z in pool:
                t=dict(copy=z);script.plan(t)
                self.assertEqual(t['script'],line_agents.copy_agent(board,'dy',z)['copy']['direction'])
                self.assertEqual(len(list(script.specs(t))),t['script']['count'])
                self.assertTrue(all(at==0 for _,_,at,*rest in script.specs(t)))
                self.assertFalse(t['fade'])
    def test_uncertain_and_sudden(self):
        z=script.candidates('BGO')[1];d=dict(z['direction'],entry='反转登场')
        self.assertEqual(script.direct(z,d)['direction']['entry'],'同时同框')
        z['title']='搭档突然出现吓一跳'
        self.assertEqual(script.direct(z,d)['direction']['entry'],'反转登场')
        p=script.direct(z,dict(d,uncertain=True))['direction']
        self.assertEqual((p['count'],p['uncertain']),(1,True))
    def test_no_automatic_stage(self):
        for state in ('内部已完成','待交接','渲染中'):
            with self.assertRaises(HTTPException):line_api.update(None,dict(state=state),dict(op='stage26',confirm=True))
    def test_swipe_and_both_marks(self):
        r=test_runner();done=row('完成',.89,.08)
        partial=[row('滤镜'),row('文字',.3)]
        full=partial+[row('标记',.57)]
        r.snapshot['image_tags'][0]['text']='身高165'
        editing=[done,row('一键标记',.12,.68)]
        r.board=Mock(return_value={'id':11})
        buf=io.BytesIO();Image.new('RGB',(576,1024)).save(buf,'PNG');r.latest=buf.getvalue()
        r.fresh=Mock(side_effect=[full,full,editing,editing,[done,row('身高165',.42,.44)],full,full,editing,editing,[done,row('兴趣摄影',.4,.37)],full])
        r.session.call.side_effect=[{'command_id':10},{'command_id':12},{'matched':True},{'command_id':14},{'matched':True}]
        self.assertEqual(r.add_tag(partial),full);self.assertTrue(r.tag_ok)
        self.assertEqual(r.session.call.call_args_list[0].args[2]['action'],'swipe')
        self.assertEqual(r.session.call.call_args.args[2]['prior'],['身高165'])
        self.assertEqual([c.args[2]['keys'] for c in r.session.call.call_args_list if c.args[2].get('action')=='chord'],[['ctrl','v'],['ctrl','v']])
        self.assertEqual([c.args[1]['text'] for c in r.phone.call_args_list],['身高165','兴趣 摄影'])
        self.assertEqual(r.board.call_count,2)
    def test_stop_on_changed_toolbar(self):
        r=test_runner();r.board=Mock()
        r.fresh=Mock(return_value=[row('文字')])
        with self.assertRaisesRegex(RuntimeError,'工具栏发生变化'):
            r.add_one([row('文字'),row('标记',.5)],'身高165')
        r.board.assert_not_called()
    def test_missing_mark_aborts(self):
        r=test_runner();r.add_one=Mock(return_value=([],dict(label='身高 165 琴')))
        r.session.call.return_value={'matched':False}
        with self.assertRaises(RuntimeError):r.add_tag([])
        self.assertFalse(r.tag_ok)
    def test_no_blind_swipe(self):
        r=test_runner()
        with self.assertRaises(RuntimeError):r.add_tag([row('标记'),row('下一步',.8)])
        r.session.call.assert_not_called();r.click_row.assert_not_called()
        full=[row('滤镜'),row('文字',.3)]
        r.fresh=Mock(return_value=full);r.session.call.return_value={'command_id':3}
        with self.assertRaises(RuntimeError):r.add_tag(full)
        self.assertEqual(r.session.call.call_count,2)
    def test_tag_binding(self):
        v=snap()
        for bad in [dict(text='身高165琴'),dict(material_id=7),dict(kind='location'),dict(y=1.1),dict(text='@联系我')]:
            s=snap();s['image_tags'][1].update(bad)
            with self.assertRaises(HTTPException):gate.tags(s)
        with self.assertRaises(HTTPException):gate.tags(dict(v,platform='douyin'))
    def test_video_duration_caption_private(self):
        hit=(0,.167,.22)
        self.assertTrue(gate.album_duration([row('00:05',.13,.26)],hit,5.24))
        for rr in [[],[row('00:05',.45,.26)],[row('00:07',.13,.26)]]:self.assertFalse(gate.album_duration(rr,hit,5.24))
        rr=[row('单人视频测试甲',.06,.13),row('今天出发',.05,.17)]
        self.assertTrue(fc.caption(rr,'douyin','单人视频测试甲','今天出发',True))
        self.assertFalse(fc.caption(rr,'douyin','单人视频测试甲','今天',True))
        self.assertFalse(fc.private_row([row('仅自己可见',.12,.75),row('公开可见',.16,.73)],'douyin'))
    def test_video_real_decode_and_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'clip.mp4'
            a.ff(['-f','lavfi','-i','testsrc2=s=270x480:r=25:d=2','-f','lavfi','-i','sine=frequency=550:duration=2','-c:v','libx264','-c:a','aac',p],limit=25)
            meta=gate.fingerprint(p,'video','douyin')
            with self.assertRaises(HTTPException):gate.fingerprint(p,'video','xhs')
            frame=gate.cover(str(p),meta['media_sha256'])
            for gallery,x,y,w,h in [(True,.1667,.22,240,240),(False,.845,.166,155,276)]:
                canvas=Image.new('RGB',(720,1600),'#222222')
                canvas.paste(ImageOps.fit(frame,(w,h)),(round(x*720-w/2),round(y*1600-h/2)))
                data=io.BytesIO();canvas.save(data,'PNG')
                self.assertTrue(fc.matches(data.getvalue(),p,'douyin',gallery))
                self.assertFalse(fc.matches(data.getvalue(),p,'xhs',gallery))
                canvas=Image.new('RGB',canvas.size,'white')
                data=io.BytesIO();canvas.save(data,'PNG')
                self.assertFalse(fc.matches(data.getvalue(),p,'douyin',gallery))
            p.write_bytes(b'wrong')
            with self.assertRaises(HTTPException):gate.fingerprint(p,'video','douyin')
    def test_preparation_not_submit(self):
        r=test_runner()
        with self.assertRaises(RuntimeError):r.publish_once()
        r.click_row.assert_not_called()
    def test_xhs_result(self):
        pixels=Image.new('RGB',(540,1200))
        rr=[row('作者甲',.12,.09),row('出发之前的一个早晨',.14,.4),row('刚刚',.07,.63),row('3浏览',.78,.63),row('评论 赞和收藏',.21,.77),row('编辑和权限设置',.5,.9),row('仅自己可见',.12,.91)]
        def f(rows):return verifier.classify(rows,pixels,'xhs','作者甲','出发之前的一个早晨')
        self.assertEqual(f(rr),'private')
        self.assertEqual(f(rr[1:]),'author')
        self.assertEqual(f(rr[:-1]),'visibility')
        self.assertEqual(f(rr+[row('上传中')]),'editor')
    def test_full_receipt_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'u2_proofs';folder.mkdir()
            def put(data):
                key=hashlib.sha256(data).hexdigest();(folder/(key+'.jpg')).write_bytes(data);return key
            name,title='测试作者','单人视频测试甲'
            stamp=dt.datetime(2026,12,20,1,0,0,tzinfo=dt.timezone.utc).timestamp()
            pair=dict(first=put(b'frame-A'),second=put(b'frame-B'),stamps=[stamp+4,stamp+6],command=321,author=hashlib.sha256(name.encode()).hexdigest(),title=hashlib.sha256(title.encode()).hexdigest())
            (folder/'check-3.json').write_text(json.dumps(pair),'utf8')
            with closing(sqlite3.connect(root/'app.db')) as c:
                c.executescript("""create table commands(id,device_id,target,action,status,finished_at);
                insert into commands values(321,1,'esp32','hid_click','done','2026-12-20 01:00:03');
                create table hid_u2_verify(id,device_id,platform,state,expected,actual,draft_id,started,finished,digest);""")
                c.execute("insert into hid_u2_verify values(3,1,'douyin','verified','private','private',null,'2026-12-20 01:00:02','2026-12-20 01:00:09',?)",(pair['second'],));c.commit()
            with closing(sqlite3.connect(root/'publish_ext.db')) as c:
                c.executescript("create table publish_attempts(job_id,executor_ref); insert into publish_attempts values('abc','command:321');")
            run=dict(mode='live',prepare_only=0,job_id='abc',platform='douyin',version_id='v',device_id=1)
            job=dict(run,state='verified',visibility='private',verification_id=3,started_at='2026-12-20T09:00:01+08:00',author=name,publish_attempted=1,snapshot_json=json.dumps(dict(prepare_only=False,platform='douyin',title=title)))
            self.assertTrue(gate.receipt(run,job,root))
            for bad in [dict(author='他人'),dict(verification_id=9),dict(visibility='public'),dict(publish_attempted=0),dict(platform='xhs'),dict(device_id=2),dict(version_id='other')]:
                self.assertFalse(gate.receipt(run,dict(job,**bad),root))
            self.assertFalse(gate.receipt(dict(run,prepare_only=1),job,root))
            self.assertFalse(gate.receipt(dict(run,mode='dry_run'),job,root))
            (folder/(pair['first']+'.jpg')).write_bytes(b'changed')
            self.assertFalse(gate.receipt(run,job,root))

    def test_scripted_video_prepare_and_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'file.mp4';p.write_bytes(b'mocked-transfer')
            r=test_runner();r.job=dict(job_id='abc');r.author='作者甲';r.platform='douyin'
            r.video=True;r.latest=b'frame';r.material=dict(file=p,mime='video/mp4')
            r.preflight=Mock();r.board=Mock();r.phone.return_value=dict(detail='已存相册')
            r.snapshot=dict(platform='douyin',title='单人视频测试甲',final_text='今天出发',prepare_only=True,
                video_seconds=5.16,media_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            owner=[row('作者甲',.25,.1),row('编辑资料'),row('粉丝'),row('抖音号'),row('首页')]
            private=row('仅自己可见',.18,.74)
            editor=[row('添加作品描述',.1,.14),private]
            final=[row('单人视频测试甲',.1,.14),row('今天出发',.1,.18),private,row('发作品',.72,.91)]
            r.fresh=Mock(side_effect=[owner,owner,[row('相册')],[row('相册'),row('00:05',.1,.25)],[row('下一步',.8,.87)],editor,editor,final])
            with patch.object(fc,'matches',return_value=(0,.166,.22)),patch.object(fc,'publish_button',return_value=row('发作品')):
                r.prepare()
            self.assertEqual(r.phone.call_args_list[0].args[1]['mime'],'video/mp4')
            self.assertEqual(r.phone.call_args.args[1]['text'],'单人视频测试甲\n今天出发')
            self.assertFalse(any(x.args[0]['text']=='发作品' for x in r.click_row.call_args_list))
            self.assertEqual(r.session.call.call_count,1)
    def test_douyin_visibility_needs_lock(self):
        pixels=Image.new('RGB',(1080,2460));draw=ImageDraw.Draw(pixels)
        rr=[row('作者甲·刚刚',.12,.64),row('出发之前的一个早晨',.14,.71),row('私密',.13,.77),row('评论',.9,.64),row('收藏',.9,.7),row('更多',.9,.75)]
        def f(rows):return verifier.classify(rows,pixels,'douyin','作者甲','出发之前的一个早晨')
        self.assertEqual(f(rr),'visibility')
        draw.rectangle((956,2296,1003,2352),fill='white')
        draw.rectangle((967,2324,992,2343),fill='black')
        self.assertEqual(f(rr),'private')
        self.assertEqual(f(rr[1:]),'author')
        self.assertEqual(f(rr+[row('发布失败')]),'editor')

    def test_anchors_and_subjects(self):
        from line_maker import xhs_scripts
        for z in xhs_scripts()+script.candidates('BGO')+script.candidates('商务KTV'):
            self.assertTrue(script.anchor_ok(z['title']),z['title'])
        self.assertFalse(script.anchor_ok('慢慢整理好'))
        self.assertFalse(script.anchor_ok('好好好好好好'))
        for name in ('接手榴弹猫','猫狗共舞','采访字幕','主持人视频','羊与猫'):
            self.assertFalse(script.foreground(dict(name=name)))
        self.assertTrue(script.foreground(dict(name='疑惑猫猫')))

    def test_effect_is_classified_separately(self):
        import line_senses as av
        from unittest.mock import MagicMock
        t=dict(script={'form':'双人反差'},sound_effects=[dict(at=1,seconds=1,label='甲',start=.25,path='example.wav',sha='fixture')])
        with patch.object(av,'engine',return_value=(MagicMock(),None)),patch.object(av,'ff',return_value=b'sample'),patch.object(av,'hear',side_effect=[dict(voice=.99),dict(voice=.02)]):
            pred,more=av.classify_window(t,1,2,'甲','effect',None)
            self.assertEqual(pred['voice'],.02)
            self.assertEqual(more['mix_prediction']['voice'],.99)
