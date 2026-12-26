"""Synthetic snapshot tests only. Never invoke a provider or require rclone."""
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch, Mock
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
import cloud_sync as sync
import event_history as history


class CloudSyncTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "events.sqlite3"
        self.archive = self.root / "work/library.zip"
        self.archive.parent.mkdir()
        self.enterContext(patch.object(history,"DATABASE",self.db))
        self.disk = self.enterContext(patch.object(sync.shutil,"disk_usage",return_value=Mock(free=10**10)))
        self.enterContext(redirect_stdout(StringIO()))
        self.transport = self.enterContext(patch.object(sync,"invoke",return_value="[vault]\ntype = crypt\n"))
        self.media = self.root / "media"
        self.media.mkdir(mode=0o700)
        with closing(history.connect(self.db,create=True)) as db:
            rows = []
            for ch in (1,2,3):
                key = f"ch{ch}-" + "a"*32
                for ext in (".jpg",".avi"):
                    file = self.media / (key+ext)
                    file.write_bytes(b"simulation")
                    file.chmod(0o600)
                rows.append((time.time(),ch,"Gate","entry","person",0,key))
            history.store(db,rows + rows[:1])
            db.execute("CREATE TABLE private_data(value TEXT)")

    def test_defaults_and_database_minimization(self):
        self.assertEqual(sync.main(["--metadata"]),0)
        self.transport.assert_not_called()
        counts = sync.package(self.db,self.archive,1,0,False,False)
        self.assertEqual(counts,dict(events=4,photos=0,clips=0))
        with ZipFile(self.archive) as zipfile:
            self.assertEqual(set(zipfile.namelist()),{"events.sqlite3","manifest.json"})
            dbfile = self.root/"check.sqlite3"
            dbfile.write_bytes(zipfile.read("events.sqlite3"))
        with closing(sqlite3.connect(dbfile)) as db:
            self.assertEqual(db.execute("SELECT COUNT(media_key) FROM events").fetchone()[0],0)
            self.assertFalse(db.execute("SELECT * FROM sqlite_master WHERE name='private_data'").fetchall())

    def test_media_selection_and_restore(self):
        counts = sync.package(self.db,self.archive,1,1,True,False)
        self.assertEqual(counts,dict(events=2,photos=1,clips=0))
        with ZipFile(self.archive) as archive:
            self.assertTrue(all(not n.endswith(".avi") for n in archive.namelist()))
        self.transport.side_effect = lambda _,source,dest,*flags: shutil.copyfile(self.archive,dest)
        name = "library-20260101T000000Z-" + "1"*12
        self.assertEqual(sync.download(self.root,"vault:camera-v1",name),counts)
        self.assertEqual((self.root/"retrieved"/(name+".zip")).stat().st_mode & 0o777,0o600)
        with self.assertRaises(FileExistsError):
            sync.download(self.root,"vault:camera-v1",name)
        with self.assertRaises(ValueError):
            sync.download(self.root,"vault:camera-v1","../other")

    def test_abort_and_consent(self):
        args = ["--push","--metadata","--remote","vault","--clips"]
        with patch.object(sys.stdin,"isatty",return_value=True):
            with patch("builtins.input",return_value="no"):
                self.assertEqual(sync.main(args),0)
            self.assertEqual([call.args[0] for call in self.transport.call_args_list],["config"])
            with patch("builtins.input",return_value="UPLOAD"):
                self.assertEqual(sync.main(args),0)
            self.assertEqual([call.args[0] for call in self.transport.call_args_list],
                             ["config","config","copyto","check"])

    def test_refuse_downgrade_and_public_files(self):
        for spec in ("type=local","type=crypt\nno_data_encryption=true",
                     "type=crypt\nfilename_encryption=off"):
            self.transport.return_value="[vault]\n"+spec+"\n"
            with self.assertRaises(ValueError):
                sync.destination("vault")
        target = next(self.media.glob("*.avi"))
        target.chmod(0o644)
        with self.assertRaises(PermissionError):
            sync.media_bytes(self.media,target.name)
        link = self.media/"alias"
        link.symlink_to(self.db)
        with self.assertRaises(OSError):
            sync.media_bytes(self.media,link.name)
        self.disk.return_value=Mock(free=1)
        with self.assertRaises(OSError):
            sync.package(self.db,self.archive,1,1,False,False)

    def test_inspect_rejects_unexpected_paths(self):
        with ZipFile(self.archive,"x") as archive:
            archive.writestr("../entry",b"simulation")
        with self.assertRaises(ValueError):
            sync.inspect(self.archive)
