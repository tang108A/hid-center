"""F32-02 and F32-03: cuts between two framings, and key-frame framing checks. Offline."""
import json,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
from fastapi import HTTPException
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'_internal/extensions'),str(ROOT/'_internal/extensions/tests')]
import line_script26 as director,line_bgo30 as bgo,line_framing as framing,line_senses as senses
from test_timing_f32 import engine

def planned(z,*spoken):
    t=dict(board='BGO',platform='dy',copy=json.loads(json.dumps(z)),layers=[],auto=dict(ai={}));director.plan(t)
    with engine(*(spoken or (1.1,1.4))):director.measure(t)
    return t
def seeds(count,fx=None):
    return [z for z in bgo.pool() if z['direction']['count']==count and (fx is None or z['story30']['fx_actor']==fx)]

class Shots(unittest.TestCase):
    def test_every_plan_covers_the_whole_film(self):
        for z in bgo.pool()+director.candidates('商务KTV'):
            for words in ((.5,.6),(1.2,2.),(2.1,2.3)):
                t=planned(z,*words);s=t['shots'];self.assertEqual(s[0]['at'],0)
                for a,b in zip(s,s[1:]):self.assertAlmostEqual(a['at']+a['seconds'],b['at'],places=3)
                self.assertAlmostEqual(s[-1]['at']+s[-1]['seconds'],t['length'],places=3)
                self.assertEqual(sum(x['fx'] is not None for x in s),1)
    def test_two_shot_single_two_shot(self):
        picked=seeds(2,1);self.assertTrue(picked)
        for z in picked:
            t=planned(z);one,two=t['script']['actors']
            self.assertEqual([(x['view'],x['cast']) for x in t['shots']],[('同框',[one,two]),('单人近景',[two]),('同框',[one,two])])
            self.assertTrue(all(x['seconds']>=.88 for x in t['shots']))
            if t['script']['speech']=='反应':continue
            line=t['timeline'][1];a,b=director.closeup(t)
            self.assertEqual(line['role'],two);self.assertGreaterEqual(line['speak_at'],a)
            self.assertLessEqual(line['speak_at']+t['script']['voice'][1],b)
    def test_first_role_sound_is_never_hidden(self):
        for z in seeds(2,0)+seeds(1):
            t=planned(z);self.assertEqual(len(t['shots']),1);self.assertIsNone(director.closeup(t));self.assertNotIn('cut',t['script'])
    def test_late_entry_keeps_its_own_staging(self):
        z=seeds(2,1)[0];z['direction']['entry']='反转登场';self.assertFalse(director.cuttable(z))
    def test_edited_shots_are_blocked(self):
        t=planned(seeds(2,1)[0])
        for change in (lambda x:x['shots'].pop(),lambda x:x['shots'][1].update(cast=['别人']),lambda x:x['script'].pop('cut')):
            bad=json.loads(json.dumps(t));change(bad)
            with self.assertRaisesRegex(HTTPException,'镜头安排|时间轴'):director.check(bad)
        t['shots']=json.loads(json.dumps(t['shots']))
        with self.assertRaisesRegex(HTTPException,'角色数量'):director.check(t)
    def test_key_frames_sit_on_both_sides_of_cuts(self):
        t=planned(seeds(2,1)[0]);times=framing.moments(t['shots']);a,b=director.closeup(t)
        self.assertEqual(len(times),9);self.assertEqual(times[0],0.);self.assertAlmostEqual(times[-1],t['length']-.04,places=3)
        for cut in (a,b):self.assertTrue({round(cut-.04,3),round(cut+.04,3)}<=set(times))

class Loudness(unittest.TestCase):
    def test_limiter_never_turns_a_loud_mix_back_up(self):
        import re,subprocess,tempfile,line_maker,story_api
        rule=re.search(r'alimiter=[^\[]+',Path(line_maker.__file__).read_text('utf8')).group()
        np,_=senses.engine('yamnet')
        with tempfile.TemporaryDirectory() as box:
            out=Path(box)/'x.m4a'
            subprocess.run([str(story_api.FF),'-v','error','-y','-f','lavfi','-i','sine=f=300:d=2','-af','volume=14,afade=t=in:d=0.05,'+rule,'-c:a','aac','-b:a','128k',str(out)],check=True)
            peak=float(np.abs(senses.pcm(out)).max())
        self.assertGreater(peak,.6);self.assertLess(peak,.95)

class Framing(unittest.TestCase):
    def frame(self,x0,x1,color=(180,150,120)):
        np,_=senses.engine('yamnet');v=np.zeros((240,180,3),'int16');v[:]=(0,255,0);v[60:200,x0:x1]=color;return np,v
    def test_clean_subject(self):
        np,v=self.frame(60,120);r=framing.measure(np,v,(.3,.2,.4,.7));self.assertEqual((r['lost'],r['edge'],r['fringe']),(0,0,0))
    def test_cropped_edge_and_green(self):
        np,v=self.frame(60,120);self.assertGreater(framing.measure(np,v,(.5,.2,.4,.7))['lost'],.35)
        np,v=self.frame(0,60);self.assertGreater(framing.measure(np,v,None)['edge'],.25)
        np,v=self.frame(60,120,(130,150,120));self.assertGreater(framing.measure(np,v,None)['fringe'],.9)
        np,v=self.frame(60,60);self.assertIsNone(framing.measure(np,v,None))
    def test_crop_follows_movement_but_not_a_long_walk(self):
        import line_maker as maker
        def shot(x):
            side=96;out=[]
            for y in range(side):out+=[(180,150,120) if x<=c<x+30 and 30<=y<70 else (0,255,0) for c in range(side)]
            return bytes(v for p in out for v in p)
        near=[shot(x) for x in (30,36,24)];far=[shot(x) for x in (2,32,62)]
        x,_,w,_=maker.roomy(near,96);self.assertLessEqual(x,24/96);self.assertGreaterEqual(x+w,66/96)
        self.assertEqual(maker.roomy(far,96),maker.subject_bounds(b''.join(far),96))
    def test_one_bad_frame_warns_two_block(self):
        t=dict(shots=[dict(at=0,seconds=4,cast=['我'],view='单人')],layers=[dict(role='绿幕',label='我',path='x',start=0,at=0,seconds=4)])
        ok=dict(lost=0,edge=0,fringe=0,rim=1);bad=dict(ok,lost=.6)
        import line_maker,story_api
        for found,hard in (([ok]*3,0),([bad,ok,ok],0),([bad,bad,ok],1),([None,None,ok],1)):
            with mock.patch.object(line_maker,'green_subject_crop',return_value=None),mock.patch.object(story_api,'probe',return_value=dict(w=9,h=16)),\
                 mock.patch.object(framing,'picture',return_value=(None,None)),mock.patch.object(framing,'measure',side_effect=found):
                r=framing.inspect(t)[0];self.assertEqual(len(r['hard']),hard);self.assertEqual(bool(r['warnings']),bad in found and not hard)

if __name__=='__main__':unittest.main()
