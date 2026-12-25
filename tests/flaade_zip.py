"""Den lille ZIP kun til flåden, startet som brugeren gør det: python3 tests/flaade_zip.py"""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import flaade_zip  # noqa: E402

AABN = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Zip(unittest.TestCase):
    def setUp(self) -> None:
        self.mappe = Path(tempfile.mkdtemp()) / "min mappe"  # et mellemrum er helt almindeligt
        self.addCleanup(shutil.rmtree, self.mappe.parent, ignore_errors=True)
        self.mappe.mkdir()
        fil = self.mappe / "f.zip"
        flaade_zip.pak(fil)
        with zipfile.ZipFile(fil) as z:
            z.extractall(self.mappe)
            self.rettigheder = {i.filename: i.external_attr >> 16 & 0o777 for i in z.infolist()}
        self.ud = self.mappe / flaade_zip.MAPPE
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]

    def kommando(self) -> list:
        if os.name == "nt":
            start = ["cmd", "/c", str(self.ud / "Start-Windows.bat")]
        else:
            self.assertEqual(self.rettigheder[f"{flaade_zip.MAPPE}/Start-Mac.command"], 0o755)
            (self.ud / "Start-Mac.command").chmod(0o755)  # extractall tager dem ikke med
            start = [str(self.ud / "Start-Mac.command")]
        return [*start, "--uden-browser", "--port", str(self.port), "--mappe", str(self.mappe / "data")]

    def hent(self, sti: str) -> bytes:
        return AABN.open(f"http://127.0.0.1:{self.port}{sti}", timeout=10).read()

    def test_starter(self) -> None:
        p = subprocess.Popen(self.kommando(), stdin=subprocess.DEVNULL, start_new_session=os.name != "nt")
        self.addCleanup(self.stop, p)
        for _ in range(120):
            try:
                forside = self.hent("/")
                break
            except OSError:
                self.assertIsNone(p.poll(), "programmet stoppede")
                time.sleep(0.5)
        else:
            self.fail("svarer ikke")
        self.assertIn(b"flaade.js", forside)
        self.assertEqual(forside, self.hent("/flaade"))
        for sti in ("/flaade.js", "/visning.js", "/flaade-rapport", "/flaade-rapport.js"):
            self.assertTrue(self.hent(sti))
        self.assertTrue(json.loads(self.hent("/api/status"))["kunFlaade"])
        self.assertEqual(json.loads(self.hent("/api/flaade"))["biler"], [])
        with self.assertRaises(urllib.error.HTTPError) as fejl:
            self.hent("/lokal.js")
        self.assertEqual(fejl.exception.code, 404)
        # Et dobbeltklik mere finder det, der kører, og stopper uden fejl.
        igen = subprocess.run(self.kommando(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=60)
        self.assertEqual(igen.returncode, 0)
        self.assertIn(b"Already running", igen.stdout)

    def stop(self, p: subprocess.Popen) -> None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], stdout=subprocess.DEVNULL)
        else:
            os.killpg(p.pid, signal.SIGKILL)
        p.wait()


if __name__ == "__main__":
    unittest.main()
