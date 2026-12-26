"""F32-01: measured speech sets the cut. Speech engine is replaced, nothing is rendered or sent."""
import array,json,math,sys,tempfile,unittest,wave
from pathlib import Path
from unittest import mock
from fastapi import HTTPException
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'_internal/extensions'))
import line_script26 as director,line_bgo30 as bgo,line_api as api

def voice(file,seconds,lead=.14,tail=.30,rate=22050,amp=9000):
    body=[int(amp*math.sin(i*.12)) for i in range(round(seconds*rate))]
    data=array.array('h',[0]*round(lead*rate)+body+[0]*round(tail*rate))
    with wave.open(str(file),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate);w.writeframes(data.tobytes())
def engine(*seconds):
    def run(rows,folder):
        for i,row in enumerate(rows):voice(folder/f'voice{i}.wav',seconds[i])
    return mock.patch.object(director,'speak',side_effect=run)
def task(kind,count):
    z=next(z for z in bgo.pool() if z['direction']['speech']==kind and z['direction']['count']==count)
    t=dict(board='BGO',platform='dy',copy=json.loads(json.dumps(z)),layers=[],auto=dict(ai={}));director.plan(t);return t

class Timing(unittest.TestCase):
    def made(self,t):
        with tempfile.TemporaryDirectory() as box:return director.synthesize(t,Path(box))
    def test_nine_cases_never_cut_or_overlap(self):
        cases=[(1,.7,.8),(1,.9,1.1),(1,.5,1.6),(1,3.9,4.6),(1,4.4,5.1),(1,5.0,5.4),(2,.8,1.0),(2,1.4,1.5),(2,1.9,2.1)]
        for count,a,b in cases:
            with self.subTest((count,a,b)),engine(a,b):
                t=task('拟人',count);director.measure(t);v=self.made(t)
                self.assertEqual([x['tempo'] for x in v],[1.,1.])
                self.assertAlmostEqual(v[0]['seconds'],a,delta=.08);self.assertAlmostEqual(v[1]['seconds'],b,delta=.08)
                self.assertGreaterEqual(v[1]['start']-v[0]['start']-v[0]['seconds'],.2)
                self.assertLessEqual(v[1]['start']+v[1]['seconds'],t['length']-.38)
                for x,shot in zip(v,t['timeline']):self.assertLessEqual(x['start']+x['seconds'],shot['at']+shot['seconds'])
    def test_short_lines_lose_the_dead_air(self):
        with engine(1.0,1.9):
            t=task('拟人',1);old=t['length'];director.measure(t);self.assertLess(t['length'],old)
    def test_silent_script_never_starts_speech(self):
        for count in (1,2):
            with engine() as speak:
                t=task('反应',count);old=json.dumps(t['timeline']);director.measure(t)
                self.assertEqual(self.made(t),[]);speak.assert_not_called();self.assertEqual(json.dumps(t['timeline']),old)
    def test_direction_stays_bound(self):
        with engine(1.2,3.0):
            t=task('拟人',2);before=json.dumps(t['copy']);director.measure(t)
        self.assertEqual(json.dumps(t['copy']),before);bgo.guard(t);self.assertNotIn('voice',t['copy']['direction'])
        self.assertEqual(director.untimed(t['script']),director.untimed(t['copy']['direction']))
    def test_hand_edited_timing_is_blocked(self):
        with engine(1.2,1.5):t=task('拟人',1);director.measure(t)
        t=json.loads(json.dumps(t));p=t['script'];ok=director.retime(t['copy']['direction'],p['voice']);self.assertEqual(p,ok)
        for change in (dict(seconds=9.),dict(split=1.),dict(cue_at=.1),dict(voice=[3.,3.]),dict(actors=['别人'])):
            bad=dict(t,script={**p,**change})
            with self.assertRaisesRegex(HTTPException,'时间轴已变化'):director.check(bad)
    def test_changed_voice_after_planning_is_blocked(self):
        with engine(1.2,1.5):t=task('拟人',1);director.measure(t)
        with engine(1.2,1.9),self.assertRaises(HTTPException):self.made(t)
    def test_too_long_silent_or_missing_voice_fails(self):
        with engine(8.,8.),self.assertRaisesRegex(HTTPException,'缩短台词'):director.measure(task('拟人',1))
        def hush(rows,folder):
            for i,_ in enumerate(rows):voice(folder/f'voice{i}.wav',1,amp=0)
        with mock.patch.object(director,'speak',side_effect=hush),self.assertRaisesRegex(HTTPException,'静音'):director.measure(task('拟人',1))
    def test_old_unmeasured_task_keeps_old_rule(self):
        t=task('拟人',1)
        with engine(1.0,1.2):self.assertEqual(len(self.made(t)),2)
    def test_model_storyboard_survives_remeasure(self):
        t=task('拟人',2);p=t['copy']['direction']
        shots=[dict(text=v['text'],at=v['at'],seconds=v['seconds'],mood=v['mood'],action=t['copy'][('action','partner_action')[i]],visual_need='镜头要求'+str(i),audio_need='配音',
            reaction_type='通用绿幕') for i,v in enumerate(t['timeline'])]
        shots[0]['seconds']=round(p['split']-.18,2);shots[1]['seconds']=round(p['seconds']-p['split'],2)
        t['auto']=dict(ai=dict(status='ready'),ai_bundle=dict(storyboard=dict(shots=shots)))
        with engine(1.1,2.9),mock.patch.object(api,'record'),mock.patch.object(api,'draftfile'):api.auto_execute(None,t,5)
        self.assertTrue(t['auto']['storyboard_review']['approved'],t['auto']['storyboard_review']['issues'])
        self.assertEqual([v['visual_need'] for v in t['timeline']],['镜头要求0','镜头要求1'])
        self.assertTrue(t['script']['voice']);self.assertEqual(t['timeline'][1]['at'],t['split'])

if __name__=='__main__':unittest.main()
