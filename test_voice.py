from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock
import zipfile

from wechat_ai_exporter.cli import main
from wechat_ai_exporter.media import MediaResolver
from wechat_ai_exporter.models import MessageKind, NormalizedMessage


class VoiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "db_storage" / "message"
        self.folder.mkdir(parents=True)
        self.a = self.folder / "media_0.db"
        self.b = self.folder / "media_1.db"
        self.assets = self.root / "out" / "assets"

    def shard(self, path, rows, server="svr_id", indexed=False):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(f"CREATE TABLE VoiceInfo(local_id INTEGER, {server} INTEGER, voice_data BLOB)")
            db.executemany("INSERT INTO VoiceInfo VALUES(?,?,?)", rows)
            if indexed:
                db.execute(f"CREATE INDEX server ON VoiceInfo({server})")

    def resolve(self, paths, local=2143, server=789123, count=None):
        message = NormalizedMessage(
            "message-test", "private-chat", 12345678, "private-name", False, MessageKind.AUDIO,
            34, None, "msg/wrong.silk", 1, {"local_id": local, "server_id": server},
        )
        return MediaResolver(self.root, paths, voice_database_count=count).resolve(message, self.assets)[0]

    def test_no_single_key_or_file_guess(self):
        self.shard(self.a, [(2143, 999, b"other chat"), (111, 789123, b"other message")])
        (self.root / "msg").mkdir()
        (self.root / "msg" / "wrong.silk").write_bytes(b"wrong")
        self.assertEqual(self.resolve([self.a]).status, "not_found")
        self.assertEqual(self.resolve([self.a], server=0).status, "voice_id_missing")
        self.assertEqual(self.resolve([self.a], local=0).status, "voice_id_missing")
        self.assertEqual(self.resolve([self.a], count=2).status, "voice_search_incomplete")
        self.assertEqual(self.resolve([], count=2).status, "voice_database_not_selected")
        self.assertFalse(self.assets.exists())

    def test_conflict_after_two_identical_rows_and_across_shards(self):
        row = (2143, 789123, b"one")
        self.shard(self.a, [row, row, (2143, 789123, b"two")])
        self.assertEqual(self.resolve([self.a]).status, "ambiguous_voice_match")
        self.shard(self.b, [row], indexed=True)
        self.assertEqual(self.resolve([self.b, self.a]).status, "ambiguous_voice_match")
        self.assertFalse(self.assets.exists())

    def test_identical_silk_normalized_and_server_alias_accepted(self):
        data = b"#!SILK_V3fixture"
        self.shard(self.a, [(2143, 789123, b"\x02" + data)])
        self.shard(self.b, [(2143, 789123, data)], "server_id", True)
        record = self.resolve([self.a, self.b])
        self.assertEqual(record.status, "packaged")
        self.assertEqual((self.assets.parent / record.relative_path).read_bytes(), data)

    def test_unsupported_schema_and_empty_voice_are_not_matches(self):
        self.shard(self.a, [(2143, 999, b"wrong")], "unknown")
        self.shard(self.b, [(2143, 789123, None), (2143, 789123, b"")])
        self.assertEqual(self.resolve([self.a]).status, "voice_schema_incomplete")
        self.assertEqual(self.resolve([self.b]).status, "voice_data_missing")
        self.assertFalse(self.assets.exists())

    def arguments(self):
        return [
            "export-auto-key", "--message-database", str(self.folder / "message_0.db"),
            "--session-database", str(self.root / "session.db"),
            "--contact-database", str(self.root / "contact.db"),
            "--snapshot-dir", str(self.root / "snapshots"), "--work-dir", str(self.root / "work"),
            "--account-root", str(self.root), "--include", "audio", "--include-assets",
            "--voice-media-database", str(self.b), "--voice-media-database", str(self.a),
            "--voice-media-database", str(self.b), "--confirm-copy-attachments",
            "--conversation-id", "conversation-" + hashlib.sha256(b"private_user").hexdigest()[:12],
            "--output-dir", str(self.root / "exports"), "--confirm-read-process-memory",
            "--confirm-private-metadata", "--confirm-selection", "--confirm-read-message-bodies", "--json",
        ]

    def test_requires_voice_consent_and_rejects_unrelated_account(self):
        self.shard(self.b, [])
        self.shard(self.a, [])
        with mock.patch("wechat_ai_exporter.cli._auto_plaintext_bundle") as bundle, redirect_stderr(io.StringIO()):
            self.assertEqual(main(self.arguments()), 4)
            self.assertEqual(main(self.arguments() + [
                "--confirm-voice-media-database", "--voice-media-database", str(self.root / "other.db")
            ]), 3)
            bundle.assert_not_called()

    def test_auto_export_multiple_shards_and_shareable_diagnostics(self):
        self.shard(self.a, [(2143, 789123, b"#!SILK_V3private-a")])
        self.shard(self.b, [(2143, 999, b"unrelated"), (42, 789124, b"#!SILK_V3private-b")])
        table = "Msg_" + hashlib.md5(b"private_user").hexdigest()
        with closing(sqlite3.connect(self.folder / "message_0.db")) as db, db:
            db.execute(f'CREATE TABLE "{table}" (local_id,server_id,local_type,sort_seq,create_time,message_content)')
            db.executemany(f'INSERT INTO "{table}" VALUES (?,?,34,?,?,?)',
                           [(2143,789123,1,12345678,"private-body"), (42,789124,2,12345679,""),
                            (43,789125,3,12345680,""), (2143,0,4,12345681,"")])
        with closing(sqlite3.connect(self.root / "session.db")) as db, db:
            db.execute("CREATE TABLE SessionTable(username TEXT, last_timestamp INTEGER)")
            db.execute("INSERT INTO SessionTable VALUES('private_user', 12345681)")
        with closing(sqlite3.connect(self.root / "contact.db")) as db, db:
            db.execute("CREATE TABLE contact(username TEXT, remark TEXT, nick_name TEXT, alias TEXT)")

        @contextmanager
        def synthetic_bundle(sources, *args, **kwargs):
            self.assertEqual([sources["media"], sources["media-1"]], [self.b, self.a])
            self.assertEqual(len(sources), 5)
            yield sources, {}, None, None

        output = io.StringIO()
        with mock.patch("wechat_ai_exporter.cli._auto_plaintext_bundle", synthetic_bundle), redirect_stdout(output):
            self.assertEqual(main(self.arguments() + ["--confirm-voice-media-database"]), 0)
        payload = json.loads(output.getvalue())
        with zipfile.ZipFile(payload["archive"]) as records:
            raw = records.read("voice-diagnostics.json")
            self.assertEqual(hashlib.sha256(raw).hexdigest(),
                             json.loads(records.read("manifest.json"))["files"]["voice-diagnostics.json"]["sha256"])
            report = json.loads(raw)
        self.assertEqual(report, payload["voice_diagnostics"])
        self.assertEqual(report["databases_discovered"], 2)
        self.assertEqual(report["databases_supplied"], 2)
        self.assertEqual(report["databases_searchable"], 2)
        self.assertEqual(report["audio_messages"], 4)
        self.assertEqual([s["rows"] for s in report["databases"]], [2, 1])
        self.assertEqual([s["matched_messages"] for s in report["databases"]], [1, 1])
        self.assertEqual(report["counts_by_status"], {"packaged": 2, "voice_id_missing": 1, "not_found": 1})
        for marker in ("2143", "private", "789123", "media_", "12345678", self.root.name, "conversation-"):
            self.assertNotIn(marker.encode(), raw)
        with zipfile.ZipFile(payload["asset_archives"]["audio"]["path"]) as audio:
            self.assertCountEqual([audio.read(n) for n in audio.namelist()],
                                  [b"#!SILK_V3private-a", b"#!SILK_V3private-b"])
