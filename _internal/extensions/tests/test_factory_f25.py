"""Regression tests for read-only F25 receipt evidence and pilot isolation."""
from pathlib import Path
import sys, tempfile, sqlite3, unittest, json
from unittest import mock
from contextlib import closing
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'_internal/extensions'), str(ROOT/'python_deps')]
import line_api as api, line_audio as audio, line_assets as assets, line_ai as ledger

def item(label='Boing', idx=492, score=.93, voice=.01, music=.01):
    return audio.pilot_item(dict(name='reaction.wav',archive='',duration=.8,clipping=False,full_decode=True,
        rms_db=-14,pred=dict(voice=voice,music=music,top=[dict(id=idx,score=score,label=label)])))

class F25(unittest.TestCase):
    def test_scores_and_music(self):
        self.assertEqual(item()['pool_status'],'approved')
        self.assertEqual(item(score=.79)['pool_status'],'review')
        self.assertEqual(item('Silence',494)['pool_status'],'review')
        self.assertEqual(item(music=.7)['pool_status'],'blocked')
        self.assertEqual(item(voice=.7)['pool_status'],'blocked')
        self.assertEqual(audio.formal_status(dict(item(),proof='')),'review')
        self.assertEqual(audio.formal_status(dict(item(),stale=True)),'blocked')

    def test_pilot_no_text_overrides_or_expansion(self):
        with closing(sqlite3.connect(':memory:')) as c, tempfile.TemporaryDirectory() as root, mock.patch.object(audio,'SOURCE',Path(root)):
            c.execute('create table meta(key text primary key,info text)')
            assets.setmeta(c,'f24_scope',dict(count=1))
            audio.init(c)
            p=Path(root)/'one.wav'
            p.write_bytes(b'v1');(Path(root)/'two.wav').write_bytes(b'v2')
            z=dict(item(),sha=audio.digest(p),stat=audio.file_stat(p),path=str(p))
            c.execute('insert into audio_assets values(?,?,?,?)',(z['sha'],str(p),z['stat'],json.dumps(z)))
            self.assertEqual(audio.scan(c)['files'],1)
            with self.assertRaises(ValueError):audio.apply_ai(c,z['sha'],{})
            p.write_bytes(b'bad')
            self.assertEqual(audio.scan(c)['counts']['blocked'],1)
            self.assertEqual(audio.approved(c),[])

    def test_read_only_poll_during_writer(self):
        with tempfile.TemporaryDirectory() as tmp,mock.patch.object(assets,'STORE',Path(tmp)):
            assets.init()
            with assets.db() as c:
                c.execute('insert into tasks values(?,?,?,?,?)',('r','b',1,'running',json.dumps(dict(id='r',auto=dict(ai=dict(runs=dict(copy='r')))))))
                ledger.init(c)
            with assets.db() as writer:
                writer.execute('begin immediate')
                with mock.patch.object(ledger,'rebind',side_effect=AssertionError('GET must not write')):
                    self.assertEqual(api.detail('r')['id'],'r')
                self.assertTrue(writer.in_transaction)

    def test_ai_read_preserves_existing_transaction(self):
        with closing(sqlite3.connect(':memory:')) as c:
            ledger.init(c);c.commit();c.execute('begin immediate')
            ledger.configs(c)
            self.assertTrue(c.in_transaction)

    def test_device_preflight_even_if_ready_does_not_send(self):
        good=dict(ops='auto',platform='douyin',phone=True,board=True,control='manual',enabled=True,input='hid')
        with mock.patch.object(api.readiness,'device_status',return_value=good):
            t=dict(layers=[],platform='dy',result=dict(sha='test'))
            report=api.readiness.preflight(None,t,lambda *args:None)
            self.assertFalse(report['sent'] or report['submitted'])
            self.assertIn('视频',report['blockers'][0])
