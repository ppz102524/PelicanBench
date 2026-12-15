import unittest
import grading
import verdict


def results(points=75, candy="21", valid=True, pending=False, policy=None):
    r={"slot":0,"kind":"motion","round":1,"status":"ok","technical":{"moving":True,"score":100},
       "review":{"status":"ok","score":points,"frames":6,"version":"v1","judge":"J","comment":"评语",
                 "checks":[dict(name="实测项",ok=True)]*3+[dict(name="动作",ok=valid)]}}
    if pending:r["review"]={"status":"error","error":"评委超时。"}
    c={"slot":0,"kind":"candy","round":1,"status":"ok","grade":grading.candy_grade(candy)}
    return grading.summarize(dict(names=["A"],records=[r,c],rounds=1,policy=policy,kinds=["motion","candy"]))["report"][0]

class VerdictTests(unittest.TestCase):
    def test_exact_threshold(self):
        p=results()
        self.assertEqual((p["score"],p["decision"]["status"]),(87.5,"pass"))
        self.assertEqual(results(74)["decision"]["status"],"fail")
        self.assertEqual(results(100,valid=False)["decision"]["status"],"fail")

    def test_missing_and_failed_are_independent(self):
        p=results(pending=True)
        self.assertEqual((p["score"],p["decision"]["status"]),(100,"incomplete"))
        d=results(candy="20",pending=True)["decision"]
        self.assertEqual(d["status"],"fail")
        self.assertEqual([x["kind"] for x in d["failed"]],["candy"])
        self.assertEqual([x["kind"] for x in d["missing"]],["motion"])

    def test_custom(self):
        self.assertEqual(results(85,policy={"visual":90})["decision"]["status"],"fail")
        for bad in [{"visual":True},{"objective":0},{"drop":101},{"anything":5}]:
            with self.assertRaises(ValueError):verdict.policy(bad)

    def test_trend_requires_consistency(self):
        def rows(points,fixed=False):
            return [dict(round=i,effort="default",kind="motion",signature="abc" if fixed else str(i),
                         assessment={"score":s,"method":"v1"}) for i,s in enumerate(points,1)]
        def signal(scores):
            return verdict.trend(rows(scores),rows([95]*3),15,grading.key)
        self.assertFalse(signal([20,99,98]))
        self.assertFalse(signal([80,80,81]))
        self.assertFalse(signal([10,10]))
        self.assertEqual(signal([80,80,80])[0]["drop"],15)
        self.assertTrue(verdict.trend(rows([70,60,65],True),rows([90,80,85],True),15,grading.key)[0]["fixed"])
        self.assertFalse(verdict.trend(rows([70,60,65]),rows([90,80,85],True),15,grading.key))
