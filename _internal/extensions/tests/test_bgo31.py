"""F31: one BGO contract for model, local and replacement copy. Offline, temp database only."""
import copy,json,sqlite3,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
from fastapi import HTTPException
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'_internal/extensions'))
import line_assets as assets,line_api as api,line_bgo30 as bgo,line_agents as agents,line_ai as ai

FIELDS={'id','genre','tone','source','emotion','fx_actor','topics'}
def model(kind='双人配音'):
    dual=kind=='双人配音'
    words={'单人无声':['镜子擦了三遍','还是看不清拍子'],'单人配音':['鞋带系了两次','今天它先下班'],'双人配音':['镜子雾了吧','是你哈的气']}[kind]
    return dict(title='排练厅镜子又起雾了',parts=words,body='镜子擦了三遍，还是看不清谁跳错了',mood='无语',action='无语-呆滞-破防',pace='短停再接',
        meme='反讽隐忍',reaction_type='通用绿幕',source='real-model',dialogue='双人补刀' if dual else '单人兼容',
        partner_action='笑-憋笑-吃瓜' if dual else '',partner_mood='憋笑' if dual else '',
        direction=dict(form='双人冲突反差' if dual else '单绿幕动态',style='反讽',actors=['新人','搭档'] if dual else ['舞者'],
            relation='排练搭档' if dual else '独立视角',interaction=dual,speech='反应' if kind=='单人无声' else '拟人',reason='前一句认真后一句泄气',
            expressions=['认真','放空'],actions=['看向镜头','垂头停顿'],cue='接话',uncertain=False),
        story30=dict(genre='反讽隐忍',tone='反讽',source='真实动物',emotion='认真转放空',fx_actor=0,topics=['舞蹈日常','打工人日常','排练日常']))

class Bgo31(unittest.TestCase):
    def setUp(self):
        box=tempfile.TemporaryDirectory();self.addCleanup(box.cleanup);root=Path(box.name)
        for name,value in dict(folder=mock.Mock(return_value=root),OUT=root,safe=mock.Mock(return_value=True),COPY={}).items():
            p=mock.patch.object(assets,name,value);p.start();self.addCleanup(p.stop)
        self.c=sqlite3.connect(root/'t.db');self.c.row_factory=sqlite3.Row;self.addCleanup(self.c.close)
        self.c.executescript('create table tasks(id text primary key,batch text,rev int,status text,info text);create table events(id text,ts text,action text,info text);create table meta(key text primary key,info text);')
        self.n=0
    def make(self,candidate=None,token=None,**extra):
        self.n+=1;v=dict(platform='dy',board='BGO',qty=1,auto=True,token=token or 'bgo31-test-%04d'%self.n,**extra)
        if candidate is not None:v.update(candidate=candidate,ai=dict(status='ready',model='fixture'))
        return api.create(self.c,v)
    def same(self,t,kind):
        self.assertEqual(set(t['copy']['story30']),FIELDS)
        self.assertEqual(t['copy']['story30']['source'],'真实动物')
        self.assertLess(t['copy']['story30']['fx_actor'],t['script']['count'])
        self.assertEqual(t['copy_origin']['kind'],kind)
        self.assertEqual(t['copy_origin']['fingerprint'],bgo.fingerprint(t['copy']))
        self.assertEqual(t['copy']['key'],t['copy']['story30']['id'])
        bgo.guard(t);bgo.guard(json.loads(json.dumps(t,ensure_ascii=False)))
    def test_nine_scenes_share_one_shape(self):
        want={(1,'反应'),(1,'拟人'),(2,'拟人')}
        got=set()
        for kind in ('单人无声','单人配音','双人配音'):
            t=self.make(model(kind));self.same(t,'模型');got.add((t['script']['count'],t['script']['speech']))
        self.assertEqual(got,want)
        got=set()
        for _ in bgo.pool():t=self.make();self.same(t,'本地备用');got.add((t['script']['count'],t['script']['speech']))
        self.assertTrue(want<=got)
        got=set()
        for _ in bgo.pool():api.regenerate_copy(self.c,t);self.same(t,'自动换稿');got.add((t['script']['count'],t['script']['speech']))
        self.assertTrue(want<=got)
    def test_cleaned_candidate_keeps_story(self):
        first=agents.copy_agent('BGO','dy',model());self.assertTrue(first['approved'])
        self.assertEqual(agents.copy_agent('BGO','dy',first['copy'])['copy'],first['copy'])
    def test_bad_story_falls_back_and_says_why(self):
        def drop(key):return lambda z:z['story30'].pop(key)
        def put(key,value):return lambda z:z['story30'].update({key:value})
        cases=[lambda z:z.pop('story30'),lambda z:z.update(story30='真实动物'),lambda z:z.pop('direction')]
        cases+=[drop(k) for k in ('genre','tone','source','emotion','fx_actor','topics')]
        cases+=[put('source','真人'),put('source','待确认'),put('genre','群像盘点'),put('fx_actor',2),put('fx_actor',-1),put('fx_actor',True),put('topics',['舞蹈日常']*3),put('topics',['a'])]
        for i,change in enumerate(cases):
            with self.subTest(i):
                z=model();change(z);t=self.make(z)
                self.same(t,'本地备用');self.assertTrue(t['copy_origin']['reason'])
                self.assertEqual(t['auto']['ai']['status'],'local_fallback')
                self.assertEqual({v['used'] for v in t['auto']['roles'].values()},{'本地备用'})
    def test_three_actors_never_enter(self):
        z=model();z['direction']['actors']=['甲','乙','丙'];t=self.make(z)
        self.same(t,'本地备用');self.assertLessEqual(t['script']['count'],2)
    def test_story_is_rejected_on_other_routes(self):
        z=model();r=agents.copy_agent('商务KTV','dy',z)
        self.assertIn('STORY_SCOPE',[x['code'] for x in r['issues']]);self.assertFalse(r['approved'])
    def test_model_script_obeys_animal_source(self):
        t=self.make(model());seen=set()
        for sha,meta in bgo.dataset('cast').items():
            x=dict(sha=sha,scope=meta['scope'],role='绿幕',kind='视频',rights='已核对',usage='抖音',proof='fixture')
            ok=meta['source']=='真实动物' and meta['status']=='候选';seen.add(ok)
            self.assertEqual(bgo.eligible(t,x),ok)
        self.assertEqual(seen,{True,False})
    def test_model_script_cannot_change_after_binding(self):
        made=self.make(model())
        for change in (lambda z:z.update(body='换掉的配文'),lambda z:z['parts'].reverse(),lambda z:z['story30'].update(fx_actor=1),
                       lambda z:z['direction']['actors'].reverse(),lambda z:z.pop('story30')):
            t=copy.deepcopy(made);change(t['copy'])
            with self.assertRaises(HTTPException):bgo.guard(t)
            t.pop('copy_origin')
            if t['copy'].get('story30'):
                with self.assertRaises(HTTPException):bgo.guard(t)
    def test_repeated_token_makes_one_task(self):
        a=self.make(model(),token='same-token-0001');b=self.make(token='same-token-0001')
        self.assertEqual(a['id'],b['id']);self.assertEqual(self.c.execute('select count(*) from tasks').fetchone()[0],1)
    def test_replacement_drops_everything_derived(self):
        t=self.make(model());old=t['copy_origin']
        t.update(result=dict(id='old',copy_fingerprint=old['fingerprint']),sound_effects=[1],qc=dict(approved=True),preflight={},auto_receipt={},layers=[1],accept='x',dry='x')
        t['auto']['storyboard_review']={};t['auto']['ai_bundle']=dict(storyboard={});t['auto']['quality']=dict(decision='passed')
        api.regenerate_copy(self.c,t,'测试原因')
        for key in ('result','preflight','auto_receipt','accept','dry'):self.assertNotIn(key,t)
        self.assertEqual((t['layers'],t['sound_effects'],t['qc'],t['auto']['quality'],t['auto']['ai_bundle']),([],[],{},{},{}))
        self.assertNotIn('storyboard_review',t['auto']);self.assertEqual(t['history'][0]['id'],'old')
        self.assertEqual((t['copy_origin']['rev'],t['copy_origin']['reason'],t['copy_history']),(2,'测试原因',[old]))
        t['result']=t['history'][0]
        with self.assertRaises(HTTPException):api.result(t)
    def test_ready_does_not_count_for_missing_roles(self):
        roles=self.make(model())['auto']['roles']
        self.assertEqual([roles[k]['used'] for k in ('copy','storyboard','quality')],['模型','本地备用','本地备用'])
    def test_manual_and_old_tasks_still_read(self):
        t=self.make(custom='今天又排到很晚|先走一步|灯还没关|无语-呆滞-破防|笑-憋笑-吃瓜')
        self.assertEqual(t['copy_origin']['kind'],'人工录入');bgo.guard(t)
        old=dict(board='BGO',platform='dy',copy={k:v for k,v in model().items() if k!='story30'},layers=[]);bgo.guard(old)
    def test_ktv_has_no_bgo_record(self):
        t=api.create(self.c,dict(platform='dy',board='商务KTV',qty=1,auto=True,token='ktv-token-0001'))
        self.assertNotIn('copy_origin',t);self.assertNotIn('story30',t['copy']);api.regenerate_copy(self.c,t);self.assertNotIn('story30',t['copy'])
    def test_copy_prompt_version_moves(self):self.assertEqual(ai.ROUTES['copy']['prompt_version'],'copy.f31.v1')

if __name__=='__main__':unittest.main()
