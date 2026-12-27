import unittest, json, tempfile
from pathlib import Path
from unittest.mock import patch,Mock
from types import SimpleNamespace
import line_dispatch29 as ld, line_xhs27 as note

class F29Tests(unittest.TestCase):
    def test_stale_run_not_replayed(self):
        key='f'*32
        with tempfile.TemporaryDirectory() as tmp,patch.object(ld,'ROOT',Path(tmp)),patch.object(ld,'active',{}):
            ld.journal(key).write_text(json.dumps(dict(active=True,id=key,phase='publishing')),'utf8')
            self.assertEqual(ld.status(key)['phase'],'interrupted')
            self.assertFalse(ld.status(key)['active'])
    def test_write_conflict(self):
        key='a'*32
        with tempfile.TemporaryDirectory() as tmp,patch.object(ld,'ROOT',Path(tmp)),patch.object(ld,'active',dict(id=key,state=dict(id=key,active=True))):
            orig=ld.os.replace
            actions=[True,False]
            def once(a,b):
                if actions.pop(0):raise PermissionError()
                orig(a,b)
            with patch.object(ld.os,'replace',side_effect=once):ld.save(phase='local')
            self.assertEqual(json.loads(ld.journal(key).read_text('utf8'))['phase'],'local')
    def test_sample_consent_bound_to_one_task(self):
        sha=next(iter(note.SCENES))
        t=dict(id='t',batch='b',platform='xhs',request29=True,layers=[dict(sha=sha)],tags=['身高165','兴趣 高尔夫'],example=True,mode='private',device=1)
        s=dict(id='t',sample=True,platform='xhs',mode='private')
        with patch.object(ld,'active',dict(token='b',state=s)),patch.object(ld.qa,'cards',return_value=dict(xhs=dict(media_sha256='old'))):
            self.assertTrue(ld.permitted_sample(t))
            for change in [dict(id='other'),dict(mode='public'),dict(device=2),dict(layers=[dict(sha='old')]),dict(caption_unverified=True)]:
                self.assertFalse(ld.permitted_sample(dict(t,**change)))
            s['sample']=False
            self.assertFalse(ld.permitted_sample(t))
    def test_no_submit_for_readback(self):
        import inspect
        src=inspect.getsource(ld.read_only)
        for value in ('publish_once(', 'one_click(', 'prepare(', 'push_media'):
            self.assertNotIn(value,src)
    def test_device_signature(self):
        with patch.object(ld.qa,'idle',return_value=dict(platform='wechat',control='manual')):
            with self.assertRaises(Exception):ld.baseline()
    def test_frozen_package_requires_active_owner(self):
        with patch.object(ld,'active',{}):
            self.assertFalse(ld.package_ok(dict(package_id='abc',client_token='line17-test')))

if __name__ == "__main__": unittest.main()
