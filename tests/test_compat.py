"""Synthetic desktop bundles and databases. No real GUI, model or launchctl calls."""
import plistlib
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import manage as m
import portable
import compat


class Compatibility(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.app = self.root/'Contents'

    def bundle(self, version, identifier='com.openai.codex'):
        for name in ('MacOS/ChatGPT', compat.CLI, 'Resources/codex-cli/bin/codex'):
            file = self.app/name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b'analytics-default-enabled tungstenite::protocol')
            file.chmod(0o700)
        (self.app/'Info.plist').write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier=identifier, CFBundleExecutable='ChatGPT', CFBundleVersion=version)))

    def test_build_number_independent(self):
        for version in ('40001', '46709', '98001', 99999):
            self.bundle(version)
            self.assertTrue(compat.diagnostic(self.app))

    def test_wrong_application(self):
        self.bundle('46709', 'other')
        self.assertFalse(compat.desktop(self.app))
        self.assertFalse(compat.diagnostic(self.app))

    def test_basic_without_diagnostics(self):
        self.bundle('98001')
        cli = self.app/compat.CLI
        cli.write_bytes(b'analytics-default-enabled')
        self.assertFalse(compat.diagnostic(self.app))
        cli.write_bytes(b'analytics-default-enabled codex_api::sse::responses')
        self.assertTrue(compat.diagnostic(self.app))
        cli.unlink()
        self.assertFalse(compat.diagnostic(self.app))
        self.assertTrue(compat.desktop(self.app))

    def test_migration_no_stale_fallback(self):
        for kind, tables in compat.SCHEMA.items():
            c = sqlite3.connect(self.root/(kind+'_9.sqlite'))
            for name, fields in tables.items():
                c.execute('create table '+name+'('+fields+', extra)')
            c.close()
        compat.check_schema(self.root)
        new = self.root/'state_10.sqlite'
        new.touch()
        self.assertEqual(compat.database(self.root, 'state'), new)
        with self.assertRaises(sqlite3.Error):
            compat.check_schema(self.root)
        new.unlink()
        new.symlink_to(self.root/'state_9.sqlite')
        with self.assertRaises(sqlite3.Error):
            compat.check_schema(self.root)

    def test_portable_private_install(self):
        payload = self.root/'payload'
        dest = self.root/'dest'
        payload.mkdir(mode=0o700)
        m.copy_sources(payload)
        for name in (*m.NATIVE, 'python/bin/python3'):
            path = payload/name
            path.parent.mkdir(exist_ok=True,parents=True)
            path.touch(mode=0o700)
        portable.install(payload,dest)
        m.owned(dest)
        self.assertEqual(m.interpreter(dest), str(dest/'python/bin/python3'))
        key = (dest/'join.key').read_bytes()
        with self.assertRaises(FileExistsError):
            portable.install(payload,dest)
        self.assertEqual(key, (dest/'join.key').read_bytes())
        self.assertFalse((payload/'join.key').exists())

    def test_incomplete_payload_cleanup(self):
        payload = self.root/'payload'
        dest = self.root/'dest'
        payload.mkdir()
        with self.assertRaises(RuntimeError):
            portable.install(payload,dest)
        self.assertFalse(dest.exists())


if __name__ == '__main__':
    unittest.main()
