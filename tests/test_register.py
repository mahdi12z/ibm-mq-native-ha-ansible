import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"bin"))
from register_remote import run_pty, diagnostic
class TestPTY(unittest.TestCase):
    def test_two_passwords(self):
        secret=b'fixture-not-a-real-password'
        code="import getpass; a=getpass.getpass('Enter keystore password: '); b=getpass.getpass('Enter truststore password: '); assert a==b=='fixture-not-a-real-password'; print('MQWB1100I')"
        rc,out,n=run_pty([sys.executable,'-c',code],secret,10)
        self.assertEqual((rc,n),(0,2)); self.assertNotIn(secret,out); self.assertEqual(diagnostic(out),'MQWB1100I')
    def test_vendor_error(self):
        rc,out,n=run_pty([sys.executable,'-c',"print('MQWB1234E');raise SystemExit(2)"],b'fixture',10)
        self.assertEqual((rc,n),(2,0)); self.assertEqual(diagnostic(out),'MQWB1234E')
    def test_timeout(self):
        rc,out,n=run_pty([sys.executable,'-c',"import time;time.sleep(20)"],b'fixture',0.5)
        self.assertEqual(rc,124)
if __name__=='__main__': unittest.main(verbosity=2)
