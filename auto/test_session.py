"""Dry-run GUI preference mutation against an in-memory store; no launchd writes."""
import unittest,tempfile,sys,subprocess as sp
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import session as s
class Settings(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.state={}
        def ctl(action,key,*v):
            if action=='getenv':return self.state.get(key,'')
            if action=='setenv':self.state[key]=v[0]
            if action=='unsetenv':self.state.pop(key,None)
        for what,value in [('OFF',Path(d.name)/'disabled'),('ctl',ctl),('eligible',lambda:''),('channel',lambda:'offline')]:
            p=patch.object(s,what,value);p.start();self.addCleanup(p.stop)
        patcher=patch.object(sp,'run')
        self.process=patcher.start()
        self.addCleanup(patcher.stop)
    def test_roundtrip(self):
        self.assertEqual(s.status()['original_icon'],'unset')
        s.switch(True);s.switch(True)
        self.assertEqual(s.status(),{'current_channel':'offline','original_icon':'armed'})
        self.assertEqual(self.state,{s.KEY:str(s.BIN)})
        s.switch(False);self.assertEqual(self.state,{})
        self.assertTrue(s.OFF.exists())
        s.switch(False);s.switch(True)
        self.assertFalse(s.OFF.exists())
    def test_preserve_previous(self):
        self.state[s.KEY]='alternate'
        with self.assertRaises(RuntimeError):s.switch(True)
        self.assertEqual(self.state[s.KEY],'alternate')
    def test_preserve_replacement(self):
        s.switch(True)
        self.state[s.KEY]='future'
        s.switch(False)
        self.assertEqual(self.state[s.KEY],'future')
    def test_competing_setting(self):
        def changed(*args,**kwargs):self.state[s.KEY]='changed'
        self.process.side_effect=changed
        with self.assertRaises(RuntimeError):s.switch(True)
        self.assertEqual(self.state[s.KEY],'changed')
    def test_failed_readiness(self):
        s.switch(False)
        self.process.side_effect=ValueError('mock failure')
        with self.assertRaises(ValueError):s.switch(True)
        self.assertEqual(self.state,{})
        self.assertTrue(s.OFF.exists())
    def test_unsupported(self):
        with patch.object(s,'eligible',lambda:'version'):
            with self.assertRaises(RuntimeError):s.switch(True)
        self.assertEqual(self.state,{})
if __name__=='__main__':unittest.main()
