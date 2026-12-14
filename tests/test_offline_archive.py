import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock
import zipfile

from wechat_ai_exporter import offline_archive as v
from wechat_ai_exporter.archive_cli import parser, run
from test_chat_data import create_contact_db


@unittest.skipUnless(os.name == 'nt', 'DPAPI requires Windows')
class OfflineArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / 'vault'
        self.source = self.root / 'source'
        self.source.mkdir()
        self.dbs = {r: self.source / (r + '.db') for r in ('message', 'session', 'contact')}
        create_contact_db(self.dbs['contact'])
        table = 'Msg_' + hashlib.md5(b'room@chatroom').hexdigest()
        with sqlite3.connect(self.dbs['message']) as c:
            c.execute('CREATE TABLE Name2Id (rowid INTEGER PRIMARY KEY, user_name TEXT)')
            c.execute("INSERT INTO Name2Id VALUES (1, 'wxid_sender')")
            c.execute(f'CREATE TABLE "{table}" (local_id INTEGER, server_id INTEGER, local_type INTEGER, sort_seq INTEGER, real_sender_id INTEGER, create_time INTEGER, status INTEGER, message_content TEXT)')
            c.execute(f'INSERT INTO "{table}" VALUES (1, 401, 1, 1, 1, 1700000000, 0, "offline private hello")')
        c.close()
        with sqlite3.connect(self.dbs['session']) as c:
            c.execute('CREATE TABLE SessionTable (username TEXT)')
            c.execute("INSERT INTO SessionTable VALUES ('room@chatroom')")
        c.close()

    def save(self, **kwargs):
        return v.save(self.archive, 'Account A', 'account-a', self.dbs, **kwargs)

    def test_export_after_source_removed_without_wechat_or_network(self):
        self.save()
        for p in self.dbs.values():
            p.unlink()
        for p in self.archive.rglob('*'):
            if p.is_file():
                self.assertNotIn(b'offline private hello', p.read_bytes())
        with mock.patch('wechat_ai_exporter.key_probe.probe_database_key', side_effect=AssertionError('must be offline')), mock.patch('socket.socket', side_effect=AssertionError('no network')):
            catalog = run(parser().parse_args(['archive-list', '--archive', str(self.archive), '--confirm-read-archive']))
            cid = catalog['conversations'][0]['id']
            result = run(parser().parse_args(['archive-export', '--archive', str(self.archive), '--confirm-read-archive', '--conversation-id', cid, '--output-dir', str(self.root / 'out')]))
        self.assertEqual(result['message_count'], 1)
        with zipfile.ZipFile(result['archive']) as z:
            self.assertIn('offline private hello', z.read('transcript.md').decode())

    def test_tamper_and_wrong_unlock_fail_closed(self):
        self.save()
        with mock.patch.object(v, 'protect', side_effect=v.ArchiveError('locked')):
            with self.assertRaises(v.ArchiveError):
                v.info(self.archive)
        gen = v._generation(self.archive)
        obj = next((gen / 'objects').iterdir())
        data = bytearray(obj.read_bytes()); data[22] ^= 1; obj.write_bytes(data)
        with self.assertRaises(v.ArchiveError):
            with v.opened(self.archive):
                self.fail('corrupt archive opened')

    def test_update_rejects_other_account_and_preserves_old_generation(self):
        first = self.save()
        with self.assertRaises(v.ArchiveError):
            v.save(self.archive, 'B', 'account-b', self.dbs, update=True)
        self.assertEqual(v.info(self.archive)['generation'], first['generation'])
        with mock.patch.object(v, 'encrypt_file', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.save(update=True)
        self.assertEqual(v.info(self.archive)['generation'], first['generation'])
        second = self.save(update=True)
        self.assertNotEqual(first['generation'], second['generation'])
        self.assertEqual(v.info(self.archive, first['generation'])['label'], 'Account A')

    def test_attachment_roundtrip_and_cleanup_on_exception(self):
        account = self.root / 'account'
        attachment = account / 'msg' / 'file' / 'private.txt'
        attachment.parent.mkdir(parents=True)
        attachment.write_bytes(b'attachment secret')
        self.save(account_root=account, image_key=b'a'*16, image_xor_key=7)
        with self.assertRaises(RuntimeError):
            with v.opened(self.archive) as (root, meta):
                self.assertEqual((root/'account/msg/file/private.txt').read_bytes(), b'attachment secret')
                self.assertEqual(meta['image_key'], (b'a'*16).hex())
                opened_root = root
                raise RuntimeError('simulated export failure')
        self.assertFalse(opened_root.exists())

    def test_path_traversal_and_recoverable_removal(self):
        for bad in ('../secret', '/secret', 'C:/secret', 'a\\secret'):
            with self.assertRaises(v.ArchiveError):
                v._safe(self.root, bad)
        self.save()
        removed = v.remove(self.archive)
        self.assertFalse(self.archive.exists())
        self.assertEqual(v.info(removed)['label'], 'Account A')

    def test_missing_consent_prevents_access(self):
        with mock.patch.object(v, 'opened', side_effect=AssertionError('must not open')):
            with self.assertRaises(v.ArchiveError):
                run(parser().parse_args(['archive-list', '--archive', str(self.archive)]))

    def test_dpapi_and_multichunk_file_authentication(self):
        key = os.urandom(32)
        self.assertEqual(v.protect(v.protect(key), decrypt=True), key)
        src, enc, out = (self.root / n for n in ('large', 'encrypted', 'restored'))
        src.write_bytes(os.urandom(v.CHUNK + 17))
        v.encrypt_file(src, enc, key, 'large')
        v.decrypt_file(enc, out, key, 'large')
        self.assertEqual(src.read_bytes(), out.read_bytes())
        out.unlink()
        with self.assertRaises(v.ArchiveError):
            v.decrypt_file(enc, out, key, 'different-object')
        self.assertFalse(out.exists())

    def test_create_cli_uses_transient_bundle_and_stores_no_database_keys(self):
        from contextlib import contextmanager
        account = self.root / 'account'
        storage = account / 'db_storage'
        storage.mkdir(parents=True)
        sources = {}
        for role, db in self.dbs.items():
            target = storage / db.name
            target.write_bytes(db.read_bytes())
            sources[role] = target
        cleaned = []
        @contextmanager
        def bundle(*args, **kwargs):
            try:
                yield self.dbs, {}, bytearray(), None
            finally:
                cleaned.append(True)
        argv = ['archive-create', '--archive', str(self.archive), '--label', 'A',
                '--account-root', str(account), '--confirm-read-process-memory', '--confirm-save-private-archive']
        for role, path in sources.items():
            argv += ['--' + role + '-database', str(path)]
        with mock.patch('wechat_ai_exporter.cli._auto_plaintext_bundle', bundle):
            result = run(parser().parse_args(argv))
        self.assertTrue(cleaned)
        self.assertEqual(result['database_roles'], ['message','session','contact'])
        with v.opened(self.archive) as (_, metadata):
            self.assertNotIn('database_key', metadata)

    def test_writer_lock_preserves_existing_archive(self):
        first = self.save()
        lock = self.archive / '.archive-lock'
        lock.write_text('active')
        with self.assertRaises(v.ArchiveError):
            self.save(update=True)
        with self.assertRaises(v.ArchiveError):
            v.remove(self.archive)
        self.assertEqual(v.info(self.archive)['generation'], first['generation'])

    def test_decryption_never_removes_existing_destination(self):
        key = os.urandom(32)
        src, enc, out = (self.root / n for n in ('src', 'enc', 'out'))
        src.write_bytes(b'new')
        out.write_bytes(b'keep existing')
        v.encrypt_file(src, enc, key, 'src')
        with self.assertRaises(v.ArchiveError):
            v.decrypt_file(enc, out, key, 'src')
        self.assertEqual(out.read_bytes(), b'keep existing')
