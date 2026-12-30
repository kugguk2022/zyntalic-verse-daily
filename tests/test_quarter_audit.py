import datetime as dt
import json
from pathlib import Path
import tempfile
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from quarter_audit import TRACKS,audit,linked  # noqa: E402

class ReaderTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.day=dt.date(2027,1,1)
        self.rev='1'*40
        for tr in TRACKS:
            p=self.root/'tracks'/tr
            (p/'days').mkdir(parents=True)
            file='days/2027-01-01-run0001.jsonl'
            t=dict(i=1,track=tr,run=1,day=str(self.day),source='local',raw='ñora',display='n\u0303ora',lex=[dict(word='ÑORA')])
            run=dict(track=tr,date=str(self.day),run=1,file=file,turns=1,model_turns=0,local_turns=1,model_calls=0,judge_calls=0)
            if tr!='free':run.update(ended='2027-01-01T10:00:00Z',metrics=dict(judged=0))
            index=dict(runs=[run],total_turns=1)
            (p/file).write_text(json.dumps(t))
            (p/'state.json').write_text(json.dumps(dict(version=1,**index)))
            (p/'index.json').write_text(json.dumps(index))
    def run_check(self):
        return audit(self.root,self.day,self.day,self.rev)
    def test_partial_and_unicode(self):
        d=self.run_check()
        self.assertEqual(len(d['incomplete']),1)
        self.assertEqual(d['total']['finalized'],3)
        self.assertEqual(d['total']['linked_in_raw'],4)
        self.assertEqual(d['total']['linked_in_display'],4)
    def test_substring_is_not_token(self):
        self.assertFalse(linked(dict(display='rainbow',lex=[dict(word='rain')]),'display'))
    def test_no_data(self):
        future=dt.date(2027,1,2)
        self.assertEqual(audit(self.root,future,future,self.rev)['status'],'NO RECORDS')
    def test_index_drift(self):
        p=self.root/'tracks/free/index.json'
        p.write_text(json.dumps(dict(runs=[],total_turns=0)))
        with self.assertRaisesRegex(ValueError,'index differs'):self.run_check()
    def test_event_discontinuity(self):
        p=next((self.root/'tracks/director/days').glob('*.jsonl'))
        t=json.loads(p.read_text())
        t['i']=2
        p.write_text(json.dumps(t))
        with self.assertRaisesRegex(ValueError,'continuity'):self.run_check()
    def test_missing_day(self):
        next((self.root/'tracks/rules/days').glob('*.jsonl')).unlink()
        with self.assertRaises(FileNotFoundError):self.run_check()
    def test_unsupported_version(self):
        p=self.root/'tracks/random/state.json'
        p.write_text(json.dumps(dict(version=2)))
        with self.assertRaisesRegex(ValueError,'schema'):self.run_check()
    def test_invalid_revision(self):
        with self.assertRaisesRegex(ValueError,'revision'):audit(self.root,self.day,self.day,'main')
if __name__=='__main__':unittest.main()
