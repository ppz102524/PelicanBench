import json
import os
import pathlib
import tempfile
import time
import unittest
from unittest.mock import patch
import threading
import http.client
import sys

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import bench
import preview
import cases


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(bench,'STORE',pathlib.Path(self.tmp.name))
        p.start()
        self.addCleanup(p.stop)
        names=[dict(id='a',name='M · 1'),dict(id='b',name='M · 2')]
        p=patch.object(bench,'model_list',return_value=names)
        p.start()
        self.addCleanup(p.stop)
        self.c=dict(models=['a','b'],kinds=['logic'],rounds=3,effort='high',confirmed=6)

    def test_matched(self):
        sent=[]
        def mock(alias,prompt,effort,limit,cancel,progress):
            variant=len(sent)//2
            sent.append((alias,prompt))
            return dict(text=json.dumps(cases.make('logic',variant)['expected'],ensure_ascii=False),status='ok',seconds=0)
        with patch.object(bench.gateway,'run',mock):
            bid=bench.start(self.c)['id']
            for _ in range(100):
                if not bench.state['busy']:break
                time.sleep(.02)
            b=bench.load(bid)
            self.assertEqual([k for k,q in sent],list('abbaab'))
            self.assertEqual(len(set(q for k,q in sent)),3)
            for i in (0,2,4):self.assertEqual(sent[i][1],sent[i+1][1])
            self.assertTrue(all(e['grade']['passed']==5 for e in b['records']))
            self.assertFalse(b['running'])

    def test_confirmation_and_no_duplicate(self):
        for v in [dict(confirmed=4),dict(rounds=99),dict(models=['a','a']),dict(models=['bad','a']),dict(kinds=['unknown'])]:
            with self.assertRaises(ValueError):bench.prepare(self.c|v)

    def test_non_answer(self):
        r=dict(status='truncated',kind='logic',text='{}')
        bench.finish_record(r,{},bench.STORE)
        self.assertNotIn('grade',r)
        r=dict(status='ok',kind='logic',text='')
        bench.finish_record(r,{},bench.STORE)
        self.assertEqual(r['status'],'error')

    def test_extract(self):
        s='<html><svg></svg><script>1</script></html>'
        self.assertEqual(preview.extract('before\n'+chr(96)*3+'html\n'+s+'\n'+chr(96)*3+'\nafter',True),s)
        with self.assertRaises(ValueError):preview.extract('<svg>x',False)
        with self.assertRaises(ValueError):preview.extract('Not a picture',True)
        with self.assertRaises(ValueError):bench.load('../outside')

    def test_sample_checks(self):
        a=dict(id='legacy',created=bench.now(),origin='历史样本',names=['M'],rounds=1,
               kinds=['motion'],effort='default',planned=1,running=False,
               records=[dict(id='mock',name='M',slot=0,round=1,kind='motion',status='ok')])
        bench.save(a)
        self.assertTrue(bench.rate(dict(id=a['id'],record=a['records'][0]['id'],rating={'bird':'yes'}))['saved'])
        self.assertEqual(bench.view(a['id'])['records'][0]['rating'],{'bird':'yes'})

    def test_http_boundary(self):
        with bench.create_server() as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                def post(**extra):
                    c=http.client.HTTPConnection(server.address)
                    h={'Content-Type':'application/json','Origin':'http://'+server.address,'X-Session':bench.TOKEN}
                    c.request('POST','/history',b'{}',headers=h|extra)
                    response=c.getresponse()
                    response.read()
                    c.close()
                    return response.status
                self.assertEqual(post(),200)
                self.assertEqual(post(Host='localhost.example'),403)
                self.assertEqual(post(Origin='https://example.com'),403)
                self.assertEqual(post(**{'X-Session':'invalid'}),403)
            finally:server.shutdown()


if __name__=='__main__':
    unittest.main()
