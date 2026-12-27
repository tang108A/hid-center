"""Offline regression tests for F30. Never touches production data or devices."""
import sys, unittest
from collections import Counter
from pathlib import Path
from fastapi import HTTPException
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'_internal/extensions'))
import line_bgo30 as bgo, line_agents as agents, line_maker as maker
import line_script26 as director, line_api as api

class Bgo30(unittest.TestCase):
    def test_seed_distribution(self):
        rows=bgo.dataset('seeds')
        self.assertEqual(len(rows),21)
        self.assertEqual(set(Counter(x['genre'] for x in rows).values()),{3})
        self.assertEqual(len({x['title'] for x in rows}),21)
        self.assertEqual(len(bgo.pool()),18)
        for x in rows:
            if not x['enabled']:
                with self.assertRaises(HTTPException):bgo.build(x)
    def test_copy_and_direction(self):
        for z in bgo.pool():
            maker.checkcopy(z)
            self.assertTrue(agents.copy_agent('BGO','dy',z)['approved'])
            self.assertTrue(director.anchor_ok(z['title']))
            t=dict(board='BGO',platform='dy',copy=z)
            director.plan(t)
            bgo.guard(t)
            self.assertEqual(t['script']['count'],len(list(director.specs(t))))
            self.assertTrue(0<=z['story30']['fx_actor']<t['script']['count'])
            self.assertGreaterEqual(len(set(z['story30']['topics'])),3)
    def test_reaction_does_not_speak(self):
        for z in bgo.pool():
            if z['direction']['speech']!='反应':continue
            self.assertEqual(director.synthesize(dict(script=z['direction']),None),[])
    def test_cast_is_bound_to_source_and_rights(self):
        t=dict(board='BGO',platform='dy',copy=bgo.pool()[0])
        items=bgo.dataset('cast')
        for sha,meta in items.items():
            x=dict(sha=sha,scope=meta['scope'],role='绿幕',kind='视频',rights='已核对',usage='抖音',proof='fixture')
            self.assertEqual(bgo.eligible(t,x),meta['source']=='真实动物' and meta['status']=='候选')
            for bad in [dict(sha='no'),dict(usage='小红书'),dict(proof=''),dict(quality='blocked'),dict(quality='review'),dict(scope='错误分类')]:
                self.assertFalse(bgo.eligible(t,{**x,**bad}))
    def test_mutations_are_blocked(self):
        for change in ('route','source','actor','caption','label'):
            z=bgo.pool()[3]
            t=dict(board='BGO',platform='dy',copy=z)
            if change=='route':t['board']='商务KTV'
            if change=='source':z['story30']['source']='真人'
            if change=='actor':z['story30']['fx_actor']=1
            if change=='caption':z['body']='篡改'
            if change=='label':z['direction']['actors'][0]='未知角色'
            with self.assertRaises(HTTPException):bgo.guard(t)
    def test_ktv_unchanged(self):
        self.assertEqual(bgo.options('商务KTV'),director.candidates('商务KTV'))
        self.assertTrue(all('story30' not in z for z in bgo.options('商务KTV')))
    def test_first_actor_can_own_sound(self):
        z=bgo.pool()[3];t=dict(copy=z,script=z['direction'],length=6,match_notes=[])
        fx=dict(trim_seconds=.25,sha='f'*64,usage='抖音',rights='已核对',proof='fixture',path='fixture',name='fx',trim_start=0,sound_type='反应音效',confidence=1,ai_mode='fixture')
        with patch('line_audio.approved',return_value=[fx]),patch('line_audio.choose',return_value=fx):
            director.sound(None,t,[])
        self.assertEqual(t['sound_effects'][0]['label'],z['direction']['actors'][0])
        self.assertEqual(t['sound_effects'][0]['emotion'],z['action'])
