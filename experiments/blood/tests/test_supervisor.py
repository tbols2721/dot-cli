import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ci"))
from bounded_process import run

class SupervisorTest(unittest.TestCase):
    def test_exact_outputs_and_exit(self):
        r=run([sys.executable,"-c","import sys;print('out');print('err',file=sys.stderr);sys.exit(7)"])
        self.assertEqual((r.returncode,r.stdout,r.stderr),(7,b"out\n",b"err\n"))
    def test_stdout_limit(self):
        with self.assertRaises(ValueError):
            run([sys.executable,"-c","print('x'*5000)"],limit=100)
    def test_stderr_limit(self):
        with self.assertRaises(ValueError):
            run([sys.executable,"-c","import sys;print('x'*5000,file=sys.stderr)"],limit=100)
    def test_duration(self):
        with self.assertRaises(TimeoutError):
            run([sys.executable,"-c","import time;time.sleep(5)"],timeout=.1)
    def test_input_limit(self):
        with self.assertRaises(ValueError):
            run([sys.executable,"-c","pass"],body=b"x"*65537)
if __name__=="__main__":
    unittest.main()
