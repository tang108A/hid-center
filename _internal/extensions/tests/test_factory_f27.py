import unittest
import line_xhs27 as n
import line_match27 as rank
from unittest.mock import patch

class F27(unittest.TestCase):
    def test_tags(self):
        for h in range(165,176):
            self.assertTrue(n.valid(n.labels(h,'高尔夫')))
        for t in [['身高164','兴趣 画画'],['身高176','兴趣 旅行'],['身高165'],['身高165 明','兴趣 徒步'],['身高170','兴趣：徒步'],['身高172','兴趣 徒步！']]:
            self.assertFalse(n.valid(t))
    def test_scripts(self):
        for k,(title,a,b) in n.SCENES.items():
            self.assertTrue(n.acceptable(a+b))
            self.assertTrue(6<=len(title)<=20)
            self.assertEqual(len(k),64)
        self.assertEqual(len(set(n.TOPICS)),5)
    def test_example(self):
        t={};n.assign(t,{},None,False)
        self.assertTrue(t['example'])
        self.assertTrue(n.valid(t['tags']))
        n.assign(t,{},dict(height=170,hobby='钢琴'),True)
        self.assertFalse(t['example'])
        self.assertEqual(t['tags'],['身高170','兴趣 钢琴'])
    def test_candidates(self):
        raw=[dict(sha=x,name=x,quality=q) for x,q in [('a',''),('a',''),('b','review'),('c','blocked'),('d','')]]
        t=dict(match_notes=[])
        with patch.object(rank.b,'meta',return_value={}),patch.object(rank.b,'setmeta'),patch.object(rank,'rank',return_value=(1,[])):
            self.assertEqual(rank.pick(None,t,raw,'xx','底图',['d'])['sha'],'a')
        self.assertEqual(t['matching'][0]['candidates'],1)

    def test_xhs_author_footer_local_time(self):
        from u2_verify import classify
        import time
        stamp=time.time()-3
        r=[dict(x=x,y=y,text=s) for x,y,s in [
            (.23,.07,'测试作者'),(.04,.69,'靠窗坐一会儿吧'),(.04,.86,time.strftime('今天%H：%M',time.localtime(stamp))),
            (.83,.86,'0浏览'),(.06,.93,'仅自己可见'),(.04,.95,'编辑和权限设置'),(.45,.93,'点赞收藏评论')]]
        def check(data,ts):return classify(data,None,'xhs','测试作者','靠窗坐一会儿吧',ts)
        self.assertEqual(check(r,stamp),'private')
        self.assertEqual(check(r,stamp-3600),'time')
        self.assertNotEqual(check(r[1:],stamp),'private')
        self.assertNotEqual(check(r[:1]+r[2:],stamp),'private')
        self.assertNotEqual(check(r[:-1],stamp),'private')
        self.assertNotEqual(check(r+[dict(x=.5,y=.92,text='发布笔记')],stamp),'private')
        self.assertNotEqual(check([r[0],*r[1:4],*r[5:]],stamp),'private')
    def test_caption_limits(self):
        for k in (50,70):self.assertTrue(n.acceptable('景'*k))
        for k in (49,71):self.assertFalse(n.acceptable('景'*k))
        self.assertFalse(n.acceptable('景'*58+'#深圳'))
