import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import bench,grading,vision


class Upgrade(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.models=[dict(id=str(i),name=name,vision=i!=3) for i,name in enumerate(
            ['M · A','M · B','J · A','T · B'])]
        for p in [patch.object(bench,'STORE',self.root),patch.object(bench,'model_list',return_value=self.models)]:
            p.start()
            self.addCleanup(p.stop)
        self.cfg=dict(models=['0'],names=['M · A'],kinds=['scene','ability'],rounds=3,effort='high',seed=3728,judge='2',judgeName='J · A',confirmed=9)
        bench.cancel.clear()

    def test_confirmation(self):
        b,selected=bench.prepare(self.cfg)
        self.assertEqual((b['planned'],b['review_limit'],selected),(6,3,['0']))
        for changes in [dict(judge='1',judgeName='M · B'),dict(judge='0',judgeName='M · A'),
                        dict(judge='3',judgeName='T · B'),dict(judgeName='Z'),dict(names=['old']),
                        dict(seed=True),dict(seed=0),dict(confirmed=6)]:
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                bench.prepare(self.cfg | changes)
        self.assertEqual(bench.prepare(self.cfg | dict(judge='',confirmed=6))[0]['review_limit'],0)

    def test_seed(self):
        for kind in ['ability','scene']:
            q=bench.spec(kind,1,151)
            self.assertEqual(bench.tasks(151)[kind][1]['prompt'],q['prompt'])
            self.assertNotEqual(bench.spec(kind,1,152)['prompt'],q['prompt'])
            self.assertNotEqual(bench.spec(kind,0,151)['prompt'],q['prompt'])

    def test_sample_scoring_and_full_review_flow(self):
        r=dict(kind='motion',name='M · A',text='mock-source',image='demo.webp')
        reply=json.dumps(dict(scores=dict(pelican=9,bicycle=8,pose=7,composition=9,errors=8),
                              checks=dict(long_beak=True,wheels=True,rider_contact=True,logical_motion=True),
                              comment="离线模拟"))
        with patch.object(bench.gateway,'run',return_value=dict(status='ok',text=reply)) as send:
            v=grading.review(r,bench.BASE/'assets',self.models[2],threading.Event(),lambda _:None)
            self.assertEqual(v['score'],82)
            send.assert_called_once()
            self.assertEqual(len(send.call_args.kwargs['images']),6)
            self.assertNotIn(r['name'],send.call_args.args[1])
            self.assertNotIn(r['text'],send.call_args.args[1])
        self.assertIsNone(grading.assessment(dict(kind='still',status='ok'))['score'])

    def test_no_implicit_calls(self):
        b,_=bench.prepare(self.cfg)
        r=dict(kind='scene',name='M · A',status='ok',technical={'valid':False})
        with patch.object(bench.gateway,'run') as send:
            bench.run_review(b,r)
            self.assertFalse(r['review']['called'])
            self.assertIsNone(grading.assessment(r,True)['score'])
            send.assert_not_called()

    def test_partial_coverage(self):
        data=[dict(slot=0,kind='candy',signature='x',status='ok',grade=grading.candy_grade(t)) for t in ['21','22','21']]
        data+= [dict(slot=0,kind='scene',signature='j',status='ok',technical={'score':100},review={'error':'未评审'}),
                dict(slot=0,kind='scene',signature='j',status='error')]
        b=grading.summarize(dict(names=['M'],kinds=['candy','scene'],rounds=3,records=data,judge_name='J'))
        p=b['report'][0]
        self.assertEqual((p['score'],p['scored'],p['planned'],p['errors'],p['review_failures'],p['complete']),
                         (66.67,3,6,1,1,False))

    def test_only_compare_same_conditions(self):
        a=dict(kind='motion',signature='a',round=1,effort='high',
               assessment=dict(score=82,method='visual-2.0|J'))
        self.assertEqual(grading.matched([a],[a])['pairs'],1)
        for change in [dict(signature='x'),dict(round=2),dict(kind='scene'),dict(effort='default'),
                       dict(assessment=dict(score=79,method='visual-2.0|other judge')),
                       dict(assessment=dict(score=None,method='none'))]:
            self.assertIsNone(grading.matched([a],[a|change]))

    def test_automatic_baseline(self):
        for i,ans in enumerate(['21','13']):
            b,_=bench.prepare(self.cfg|dict(kinds=['candy'],rounds=1,confirmed=1,judge=''))
            b.update(id='test'+str(i),created=f'2026-10-0{i+1}T13:00:00',running=False)
            q=bench.spec('candy',0)
            r=bench.record('candy',0,0,b,q,dict(status='ok',text=ans),bench.now())
            bench.finish_record(r,q,self.root)
            b['records'].append(r)
            bench.save(b)
        self.assertEqual(bench.view('test1')['report'][0]['baseline']['delta'],-100)

    def test_candy_minimum(self):
        # For each possible number of draws, enumerate both flavour-presence flags.
        def outcomes(counts,n):
            a,p,w=counts
            return {(i>0,j>0) for i in range(a+1) for j in range(p+1) if 0<=n-i-j<=w}
        good=[i+j for i in range(25) for j in range(18) if all(
            a and d or b and c for a,b in outcomes((7,9,8),i) for c,d in outcomes((7,6,4),j))]
        self.assertEqual(min(good),21)
        self.assertEqual(grading.candy_grade('21')['passed'],1)
        self.assertEqual(grading.candy_grade('121')['passed'],0)

if __name__=='__main__':unittest.main()
