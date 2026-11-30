import csv, tempfile, unittest
from pathlib import Path
from stress_audit import summarize
from sweep import POLICIES

class StressChecks(unittest.TestCase):
    def write(self,path,exclude=0):
        with path.open('w',newline='') as fp:
            w=csv.writer(fp);w.writerow('case policy standby foot arrivals complete waiting in_transit exposure_min BR_max_day_gap'.split());w.writerows((0,p,v,f,10,8,1,1,20-j,50+j) for j,(p,v,f) in enumerate(POLICIES[:len(POLICIES)-exclude]))
    def test_paired_counts(self):
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/'in',Path(t)/'out';self.write(a);self.assertEqual(1,summarize(a,b));rows=list(csv.DictReader(b.read_text().splitlines()));self.assertEqual('1',rows[-1]['lower_exposure_but_longer_BR_gap']);self.assertEqual('0',rows[0]['higher_exposure'])
    def test_partial_case_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/'in',Path(t)/'out';self.write(a,1)
            with self.assertRaises(AssertionError):summarize(a,b)
            self.assertFalse(b.exists())
