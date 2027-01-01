"""Regression: the retired temporary service is not reachable via shared CLI."""
import subprocess
import sys
from pathlib import Path
import unittest
SCRIPT=Path(__file__).with_name("gc-services.py")
class RetiredService(unittest.TestCase):
    def invoke(self,*args):
        return subprocess.run([sys.executable,"-B",str(SCRIPT),*args],capture_output=True,text=True,timeout=10)
    def test_retired_service_refused_at_parser(self):
        for args in (("auth-check","stirling"),("login","stirling"),("logout","stirling"),
                     ("api","stirling","GET","/api/v1/info/status"),
                     ("lifecycle","restart","stirling","--component","fixture"),
                     ("lifecycle","restart","stirling-pdf","--component","fixture")):
            with self.subTest(args=args):
                r=self.invoke(*args)
                self.assertEqual(r.returncode,2)
                self.assertIn("Unknown managed service" if args[0]=="lifecycle" else "invalid choice",r.stderr)
    def test_drive_operations_retained(self):
        r=self.invoke("transfer","drive","--help")
        self.assertEqual(r.returncode,0)
        for op in ("create","snapshot","replace","rename-folder","folder-snapshot"):
            self.assertIn(op,r.stdout)
if __name__=="__main__":
    unittest.main()
