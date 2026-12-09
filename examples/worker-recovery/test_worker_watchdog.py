import subprocess
import sys
import time
import unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name("worker_watchdog.py")

class WatchdogTests(unittest.TestCase):
    def run_case(self, mode, cancel=None):
        with subprocess.Popen([sys.executable,"-I",str(SCRIPT),mode],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              text=True) as proc:
            start=time.monotonic()
            try:
                if cancel=="eof":
                    proc.stdin.close()
                elif cancel=="data":
                    proc.stdin.write("cancel");proc.stdin.flush()
                proc.wait(timeout=4)
                return proc.returncode,proc.stdout.read().strip(),proc.stderr.read(),time.monotonic()-start
            finally:
                if proc.poll() is None: proc.kill();proc.wait()

    def test_success(self):
        self.assertEqual(self.run_case("ok")[:3],(0,"MESH_WATCHDOG_OK_REAPED",""))

    def test_deadline(self):
        code,out,err,elapsed=self.run_case("hang")
        self.assertEqual((code,out,err),(1,"MESH_WATCHDOG_UNAVAILABLE_REAPED",""))
        self.assertGreaterEqual(elapsed,0.7)
        self.assertLess(elapsed,4)

    def test_coordinator_disconnect(self):
        self.assertEqual(self.run_case("hang","eof")[:3],(1,"MESH_WATCHDOG_UNAVAILABLE_REAPED",""))

    def test_unexpected_input_cancels(self):
        self.assertEqual(self.run_case("hang","data")[:3],(1,"MESH_WATCHDOG_UNAVAILABLE_REAPED",""))

    def test_actual_coordinator_death_closes_liveness_pipe(self):
        code = ("import subprocess,sys,time; "
                "p=subprocess.Popen([sys.executable,'-I',sys.argv[1],'hang'],stdin=subprocess.PIPE); "
                "print('READY',flush=True); time.sleep(60)")
        with subprocess.Popen([sys.executable,"-I","-c",code,str(SCRIPT)],
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as coordinator:
            try:
                self.assertEqual(coordinator.stdout.readline().strip(),"READY")
                coordinator.kill()
                out,err=coordinator.communicate(timeout=4)
                self.assertEqual(out.strip(),"MESH_WATCHDOG_UNAVAILABLE_REAPED")
                self.assertEqual(err,"")
            finally:
                if coordinator.poll() is None: coordinator.kill();coordinator.wait()

    def test_unlisted_mode(self):
        self.assertEqual(self.run_case("unlisted")[:3],(2,"",""))

if __name__=="__main__": unittest.main()
