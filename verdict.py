"""可解释的逐项判定。绝对通过线与历史变化相互独立。"""
from collections import defaultdict
from statistics import mean

DEFAULTS = dict(visual=75, objective=80, drop=15)
VERSION = "checks-v1"
ART = {"motion", "scene", "still"}


def policy(values=None):
    if values is None:
        return DEFAULTS.copy()
    if not isinstance(values, dict) or set(values) - set(DEFAULTS):
        raise ValueError("通过线设置无效。")
    out = DEFAULTS | values
    if any(type(n) is not int or not 1 <= n <= 100 for n in out.values()):
        raise ValueError("通过线和下降幅度应为 1 到 100 的整数。")
    return out


def evaluate(batch, records):
    rules = policy(batch.get("policy"))
    index = {(r["kind"], r.get("round", 1)): r for r in records}
    items = []
    for k in batch["kinds"]:
        gate = 100 if k == "candy" else rules["visual" if k in ART else "objective"]
        for n in range(1, batch["rounds"] + 1):
            r = index.get((k,n), {})
            assessment = r.get("assessment", {})
            score = assessment.get("score")
            detail = dict(kind=k, round=n, score=score, threshold=gate)
            if score is None:
                status = "missing"
                why = None
                if r.get("review",{}).get("status")=="invalid":
                    why = r.get("technical", {}).get("reason")
                why = why or r.get("preview_error") or r.get("grading_error") or assessment.get("note") or "本轮未执行。"
                if r.get("status")=="cancelled":
                    why="本轮已停止。"
                if r and k in ART and assessment.get("method")=="technical":
                    why="仅完成本地检查，缺少看图评审。" if r.get("technical",{}).get("valid") else why
            elif k=="candy":
                status = "pass" if score==100 else "fail"
                got = r["grade"]["checks"][0].get("actual","")
                why = "答对最少 21 颗。" if status=="pass" else f"应答最少 21 颗，收到「{str(got)[:48]}」。"
            elif k in ART:
                v = r.get("review", {})
                checks = v.get("checks", [])
                failed = [c["name"] for c in checks if c.get("ok") is False]
                if (len(checks)<{"still":3,"motion":4,"scene":6}[k]
                    or (k!="still" and (v.get("frames",0)<6 or not r.get("technical",{}).get("moving")))):
                    status,why = "missing","画面或核验项不完整，无法确认骑行动作和构图。"
                elif failed or score<gate:
                    status = "fail"
                    why = (("未满足“"+"、".join(failed)+"”。") if failed else "") + v.get("comment","")
                else:
                    status,why = "pass","通过画面和关键特征核验。"
            else:
                status = "pass" if score>=gate else "fail"
                why = assessment.get("note","")
            items.append(detail | dict(status=status,reason=why))
    failed = [x for x in items if x["status"]=="fail"]
    missing = [x for x in items if x["status"]=="missing"]
    status = "running" if batch.get("running") else "fail" if failed else "incomplete" if missing or not items else "pass"
    return dict(status=status,version=VERSION,items=items,failed=failed,missing=missing,
                passed=sum(x["status"]=="pass" for x in items))


def trend(current, previous, threshold, key):
    """每项至少 3 个有效配对，均分及至少 2/3 的单轮都降到门槛才报警。"""
    old = {key(r):r for r in previous if r["assessment"]["score"] is not None}
    groups = defaultdict(list)
    for r in current:
        other = old.get(key(r))
        score = r["assessment"]["score"]
        if not other or score is None:
            continue
        groups[r["kind"]].append((r["round"],other["assessment"]["score"],score))
    signals = []
    for kind, pairs in groups.items():
        # A repeated fixed prompt has no shared sampling seed. Compare distributions
        # conservatively against the historical mean rather than pairing random draws.
        if len({p[0] for p in pairs}) < 3:
            continue
        before, after = mean(p[1] for p in pairs), mean(p[2] for p in pairs)
        fixed = len({r["signature"] for r in current if r["kind"]==kind})==1
        losses = sum((before if fixed else a)-b >= threshold for _,a,b in pairs)
        if before-after>=threshold and losses*3>=len(pairs)*2:
            signals.append(dict(kind=kind,before=round(before,2),after=round(after,2),drop=round(before-after,2),
                                losses=losses,rounds=len(pairs),fixed=fixed,threshold=threshold))
    return signals
