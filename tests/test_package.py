"""Exercise file layout in private temp folders. Do not start any GUI helpers."""
from pathlib import Path
import hashlib
import json
import plistlib
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import manage


class Package(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stage=Path(tmp.name).resolve()/'guard'

    def test_fresh_install(self):
        manage.fresh(self.stage, native=lambda _:None)
        self.assertTrue(manage.owned(self.stage).startswith('gui/'))
        for name in ('inside/private.json','join.key','inside/panel.plist'):
            self.assertEqual((self.stage/name).stat().st_mode & 0o777,0o600)
        self.assertEqual((self.stage/'join.key').stat().st_size,32)
        p = json.loads((self.stage/'inside/private.json').read_text())
        self.assertEqual(len(p['key']),43)
        self.assertFalse(p['thread'])
        job=plistlib.loads((self.stage/'inside/panel.plist').read_bytes())
        self.assertEqual(str(p['port']),job['Sockets']['Panel']['SockServiceName'])
        self.assertEqual(job['Sockets']['Panel']['SockNodeName'],'127.0.0.1')
        self.assertEqual(job['ProgramArguments'][-1],str(self.stage/'inside/service.py'))
        self.assertFalse((self.stage/'monitor.sqlite').exists())
        self.assertFalse(json.loads((self.stage/'profiles.json').read_text())['approved'])

    def test_existing_install_preserved(self):
        self.stage.mkdir(mode=0o700)
        existing=self.stage/'my-file'
        existing.write_text('sentinel')
        with self.assertRaises(FileExistsError):manage.fresh(self.stage)
        with self.assertRaises(RuntimeError):manage.owned(self.stage)
        self.assertEqual(existing.read_text(),'sentinel')

    def test_failed_build_does_not_leave_stage(self):
        def fail(_):raise RuntimeError('mock compiler failed')
        with self.assertRaises(RuntimeError):manage.fresh(self.stage,native=fail)
        self.assertFalse(self.stage.exists())

    def test_offline_modeltrace_and_attributions(self):
        manage.fresh(self.stage, native=lambda _:None)
        for key in ('is-gpt-nerfed','codex-monitor','modeltrace','codex-routing-detector'):
            notice=(self.stage/'licenses'/(key+'.txt')).read_text()
            self.assertIn('Permission is hereby granted',notice)
            self.assertIn('Copyright',notice)
        # Verify the same unmodified upstream files in the package, not only the source tree.
        for name,oid in [('core.mjs','b805da6a1ec0885ccc1cb792a8fbb606dcd0ea85'),
                         ('bank.json','5f5109f6f265f2278ba6eddd2b2e9822457429aa')]:
            data=(self.stage/'inside'/('modeltrace-'+name)).read_bytes()
            self.assertEqual(hashlib.sha1(b'blob %d\0'%len(data)+data).hexdigest(),oid)
        self.assertEqual(len(json.loads(data)['models']),23)

    def test_scoped_operations(self):
        manage.fresh(self.stage,native=lambda _:None)
        with patch.object(manage,'INSTALL',self.stage), patch.object(manage,'CONFIG',self.stage.parent), \
             patch.object(manage,'command') as run, patch.object(manage,'control',return_value='stopped') as ctl, \
             patch.object(manage,'bundle_check'), patch.object(sys,'platform','darwin'), patch.object(manage.os,'getuid',return_value=manage.os.getuid() or 1001), patch.object(manage,'private_dir'):
            run.return_value.returncode=0
            manage.main('start')
            self.assertEqual([c.args[0] for c in ctl.call_args_list],['hotkey/control.py','compact/control.py'])
            manage.main('enable')
            ctl.assert_called_with('auto/session.py','enable')
            manage.main('stop')
            run.assert_called_with('/bin/launchctl','bootout',manage.owned(self.stage))
            (self.stage.parent/'config.toml').write_text('model-guard/guard.py')
            with self.assertRaises(RuntimeError):manage.main('archive')
            self.assertTrue(self.stage.is_dir())

    def test_unexpected_panel_rejected(self):
        manage.fresh(self.stage,native=lambda _:None)
        job=self.stage/'inside/panel.plist'
        p=plistlib.loads(job.read_bytes())
        p['Sockets']['Panel']['SockNodeName']='0.0.0.0'
        job.write_bytes(plistlib.dumps(p))
        with self.assertRaises(RuntimeError):manage.owned(self.stage)


if __name__=='__main__':unittest.main()
