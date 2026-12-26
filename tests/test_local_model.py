"""Exercise the private runtime lifecycle with fakes and no model files."""
from contextlib import redirect_stderr
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import camera_viewer
import local_model
from web_data import Portal


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for rel in ("bin/ollama","models/manifests/registry.ollama.ai/library/qwen3-vl/2b"):
            target = self.root / rel
            target.parent.mkdir(parents=True,exist_ok=True)
            target.touch()

    def test_private_environment(self):
        with patch.dict(os.environ, {"OLLAMA_HOST":"example.org","OLLAMA_ORIGINS":"*",
                                     "HTTP_PROXY":"example.org","OLLAMA_NO_CLOUD":"0"}):
            env = local_model.environment(self.root)
        self.assertEqual(env["OLLAMA_NO_CLOUD"],"1")
        self.assertEqual(env["OLLAMA_NUM_PARALLEL"],"1")
        self.assertEqual(env["OLLAMA_HOST"],"127.0.0.1:11434")
        self.assertNotIn("OLLAMA_ORIGINS",env)
        self.assertNotIn("HTTP_PROXY",env)
        self.assertEqual(Path(env["HOME"]).stat().st_mode & 0o777,0o700)
        self.root.chmod(0o755)
        with self.assertRaises(PermissionError):
            local_model.environment(self.root)

    def test_managed_server_closes_after_review_failure(self):
        child = Mock()
        child.poll.return_value = None
        with patch("local_model.socket.socket"), patch("local_model.ready",return_value=True), \
                patch("local_model.subprocess.Popen",return_value=child) as launch:
            with self.assertRaises(KeyboardInterrupt):
                with local_model.running(self.root) as name:
                    self.assertEqual(name,"qwen3-vl:2b")
                    raise KeyboardInterrupt
            self.assertEqual(launch.call_args.args[0][-1],"serve")
            child.terminate.assert_called_once()
            child.wait.assert_called_once()

    def test_busy_port_or_missing_install(self):
        with patch("local_model.socket.socket") as sock, patch("local_model.subprocess.Popen") as launch:
            sock.return_value.__enter__.return_value.bind.side_effect = OSError
            for root in (self.root,self.root/"absent"):
                with self.assertRaises(OSError), local_model.running(root):
                    self.fail("Unexpected inference")
            launch.assert_not_called()

    def test_cli_conflicts(self):
        for flags in (["--local-ai"], ["--web","--local-ai","--web-port","11434"],
                      ["--web","--local-ai","--vision-model","other"]):
            with patch.object(sys,"argv",["viewer",*flags]), redirect_stderr(StringIO()), \
                    self.assertRaises(SystemExit):
                camera_viewer.main()

    def test_settings_and_capture_status(self):
        for live in (True,False):
            portal = Portal(self.root/"events.sqlite3",live=live)
            with self.assertRaises(ValueError):
                portal.update_settings(portal.settings)
            portal.publish({}, {}, False, saving=True, storage_issue=True)
            state = portal.status()
            self.assertFalse(state["detection"])
            self.assertTrue(state["saving"])
            self.assertTrue(state["storageIssue"])
            self.assertFalse(state["recording"])
