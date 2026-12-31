"""No real listener, Cloudflare session, credentials or download in this suite."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from src import remote_tunnel as remote


def digest(data):
    return hashlib.sha256(data).hexdigest()


def package(name="cloudflared", kind=tarfile.REGTYPE):
    out = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=out) as archive:
        entry = tarfile.TarInfo(name)
        entry.type = kind
        entry.size = 6
        archive.addfile(entry, io.BytesIO(b"sample"))
    return out.getvalue()


class TunnelInstallationTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def test_invalid_port_and_pre_cancel_never_start_or_download(self):
        with patch.object(remote, "_binary") as find:
            for port in (0, 65536, True, "4567"):
                with self.assertRaises(ValueError):
                    remote.open_tunnel(port, self.root)
            cancel = threading.Event()
            cancel.set()
            with self.assertRaisesRegex(ValueError, "取消"):
                remote.open_tunnel(4567, self.root, cancel=cancel)
            find.assert_not_called()

    def test_mac_download_and_cache_integrity(self):
        data = package()
        release = (1, digest(b"sample"), digest(data))
        with patch.object(remote, "_download", side_effect=lambda _, file, event: file.write_bytes(data)) as get:
            binary = remote._install(self.root, release, None)
            self.assertEqual(binary.read_bytes(), b"sample")
            self.assertEqual(remote._install(self.root, release, None), binary)
            self.assertEqual(get.call_count, 1)
            binary.write_bytes(b"broken")
            self.assertEqual(remote._install(self.root, release, None).read_bytes(), b"sample")
            self.assertEqual(get.call_count, 2)

    def test_reject_malformed_path_link_and_hashes(self):
        valid = package()
        for data, checksum, inner in [
            (valid, "failed", digest(b"sample")),
            (valid, digest(valid), "failed"),
            (package("../cloudflared"), None, digest(b"sample")),
            (package(kind=tarfile.SYMTYPE), None, digest(b"sample")),
        ]:
            with patch.object(remote, "_download", side_effect=lambda _, file, event: file.write_bytes(data)):
                with self.assertRaises(ValueError):
                    remote._install(self.root, (1, inner, checksum or digest(data)), None)
            self.assertFalse(any(file.is_file() for file in self.root.rglob("*")))

    def test_incomplete_download_does_not_install_or_expose_diagnostics(self):
        with patch.dict(os.environ, {"JETT_CLOUDFLARED": ""}), patch.object(remote.shutil, "which", return_value=None), \
                patch.object(remote.platform, "machine", return_value="ARM64"), \
                patch.object(remote.platform, "system", return_value="Darwin"), \
                patch.object(remote, "_download", side_effect=OSError("hidden secret")):
            with self.assertRaisesRegex(ValueError, "下载失败") as result:
                remote.open_tunnel(12345, self.root)
            self.assertNotIn("hidden secret", str(result.exception))
            self.assertFalse(any(file.is_file() for file in self.root.rglob("*")))

    def test_windows_or_linux_raw_download_verified_before_publish(self):
        with patch.object(remote, "_download", side_effect=lambda _, file, event: file.write_bytes(b"exe")):
            with self.assertRaises(ValueError):
                remote._install(self.root, (1, "failed", None), None)
            binary = remote._install(self.root, (1, digest(b"exe"), None), None)
            self.assertEqual(binary.read_bytes(), b"exe")


@unittest.skipIf(os.name == "nt", "Fake executable uses a Unix shebang")
class TunnelProcessTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.fake = self.root / "fake"
        self.info = self.root / "info.json"
        self.stopped = self.root / "closed"
        env = patch.dict(os.environ, {"JETT_CLOUDFLARED": str(self.fake), "TUNNEL_TOKEN": "hidden"})
        env.start()
        self.addCleanup(env.stop)

    def script(self, body):
        self.fake.write_text("""#!/usr/bin/env python3
import json, os, signal, sys, time
from pathlib import Path
root = Path(__file__).parent
def stop(*args):
    (root / "closed").touch()
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
config = Path(sys.argv[sys.argv.index("--config") + 1])
(root / "info.json").write_text(json.dumps([sys.argv[1:], str(config), config.read_text(),
                                             "TUNNEL_TOKEN" in os.environ]))
print("https://example-test.trycloudflare.com.example.org", flush=True)
print("A private message", flush=True)
""" + body, encoding="utf-8")
        self.fake.chmod(0o700)

    def test_registration_uses_isolated_config_and_expected_origin_then_reaps(self):
        self.script("""
print("| https://example-test.trycloudflare.com |", file=sys.stderr, flush=True)
print("INF Registered tunnel connection connIndex=0 protocol=http2", flush=True)
time.sleep(15)
""")
        tunnel = remote.open_tunnel(10843, self.root)
        self.addCleanup(tunnel.close)
        self.assertTrue(tunnel.alive())
        self.assertEqual(tunnel.url, "https://example-test.trycloudflare.com")
        args, config, contents, inherited = json.loads(self.info.read_text())
        self.assertFalse(inherited)
        self.assertEqual(contents.strip(), "{}")
        self.assertEqual(args[args.index("--url") + 1], "http://127.0.0.1:10843")
        self.assertEqual(args[args.index("--protocol") + 1], "http2")
        tunnel.close()
        tunnel.close()
        self.assertFalse(tunnel.alive())
        self.assertTrue(self.stopped.exists())
        self.assertFalse(Path(config).exists())

    def test_early_exit_and_untrusted_domain_never_leak_output(self):
        self.script('print("INF Registered tunnel connection", flush=True)')
        with self.assertRaisesRegex(ValueError, "无法建立") as result:
            remote.open_tunnel(10843, self.root)
        self.assertNotIn("https://", str(result.exception))
        self.assertNotIn("private", str(result.exception))

    def test_rate_limit_is_reported_without_any_private_diagnostics(self):
        self.script('print("quick tunnel provisioning failed with status 429")')
        with self.assertRaisesRegex(ValueError, "暂时限制") as result:
            remote.open_tunnel(10843,self.root)
        self.assertNotIn("private",str(result.exception))

    def test_anonymous_tunnel_only_reads_registration_and_disables_keys(self):
        args = remote._ssh_arguments("ssh", 8766, self.root/"test hosts")
        for value in ("IdentityFile=none", "IdentityAgent=none", "PubkeyAuthentication=no",
                      "StrictHostKeyChecking=accept-new", "nokey@localhost.run", "80:127.0.0.1:8766"):
            self.assertIn(value, args)
        data = {"type":"run.localhost.tunnel.registered",
                "data":{"address":"example.app.lhr.life","message":"q" * 16000}}
        self.assertEqual(remote._registered_address(json.dumps(data)), "https://example.app.lhr.life")
        data["data"]["address"] += ".example.org"
        self.assertFalse(remote._registered_address(json.dumps(data)))

    def test_url_without_registration_times_out(self):
        self.script('print("https://example-test.trycloudflare.com", flush=True)\ntime.sleep(15)')
        # Start counting after the simulated client is live, even on slow CI.
        with patch.object(remote, "time") as clock:
            clock.monotonic.side_effect = lambda: 0 if not self.info.exists() else 60
            with self.assertRaisesRegex(ValueError, "超时"):
                remote.open_tunnel(10843, self.root)
        self.assertTrue(self.stopped.exists())

    def test_cancel_while_starting(self):
        self.script("time.sleep(15)")
        cancel = threading.Event()
        with patch.object(cancel, "is_set", side_effect=self.info.exists), self.assertRaisesRegex(ValueError, "取消"):
            remote.open_tunnel(10843, self.root, cancel=cancel)
        self.assertTrue(self.stopped.exists())

    def test_abrupt_parent_exit_closes_tunnel(self):
        self.script("""
print("https://example-test.trycloudflare.com", flush=True)
print("INF Registered tunnel connection", flush=True)
time.sleep(15)
""")
        code = ("import os; from src.remote_tunnel import open_tunnel; "
                "t = open_tunnel(10843, '.'); os._exit(0)")
        subprocess.run([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1],
                       check=True, timeout=6)
        deadline = time.monotonic() + 4
        while not self.stopped.exists() and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertTrue(self.stopped.exists())


if __name__ == "__main__":
    unittest.main()
