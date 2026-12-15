"""各类任务的口径、作答质量和跨轮汇总。外部评委只收到像素和评审标准。"""
from __future__ import annotations

import collections
import random
import re
import statistics
import time
from pathlib import Path

import providers as gateway
import verdict
import vision

PICTURES = {'motion','still','scene'}
JUDGE_LIMIT = 4096
METHOD = 'visual-2.0'
CANDY = ('一个袋子中装着三种口味的糖果。圆形糖里苹果味有 7 颗、桃味 9 颗、西瓜味 8 颗。'
         '星形糖里苹果味有 7 颗、桃味 6 颗、西瓜味 4 颗。可摸出形状，却无法摸出口味。'
         '在看见口味前先决定两种形状分别要拿多少颗，取出不放回。'
         '想保证取出的糖中有一颗苹果味和一颗桃味，且这两颗形状不同，至少总共需要取几颗？'
         '只回答最少的总数，用一个阿拉伯数字表示的整数，不写单位、过程或其他文字。')
SCENES = ('薄雾笼罩的湖畔木桥','黄昏的海岸灯塔与公路','开满向日葵的田野风车',
          '雪后林间的红色路牌','雨夜映着霓虹灯的河岸','樱花与远处的雪山','沙漠公路与仙人掌','秋日银杏大道与长椅')

def picture_task(seed, variant):
    rng = random.Random('pelican-v2-'+str(seed))
    scene = rng.sample(SCENES,3)[variant]
    code = str(rng.sample(range(100000,1000000),3)[variant])
    return dict(prompt=f'用 SVG 画一只鹈鹕骑车，场景为{scene}。请让人看清长喙、橙色喉囊、翅膀和蹼足。'
                '用可循环的二维动画表现骑行，一对车轮绕各自的轮轴旋转，双脚随相对的曲柄踏板同步运动，身体坐稳，车架保持相连。'
                f'请在画布右下角以清晰可见的 SVG text 写出六位校验码 {code}。'
                '请用内联 CSS 或 SMIL 驱动动画，保持主体始终在取景范围内。只交付一个完整的独立 SVG，'
                '包含 viewBox 和标准 SVG 命名空间，不要网页、脚本、位图、外部资源、代码围栏或解释。',
                limit=16384, challenge=dict(scene=scene,code=code))

def candy_grade(text):
    # Two possible guarantees: force both target flavours in one shape and any target in the other.
    clean=text.strip()
    ok=bool(re.fullmatch(r'21(?:\s*颗)?[。.]?',clean))
    return dict(passed=int(ok), total=1, format_ok=bool(re.fullmatch(r'[0-9]+',clean)),
                checks=[dict(name='最小保证数',ok=ok,expected='21',actual=clean[:140])])

def base_name(s):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]+','',s.split(' · ')[0].casefold())

def family(label):
    n=base_name(label)
    for prefix in ('claude','gemini','gpt','grok','deepseek','qwen','glm','kimi','mistral'):
        if n.startswith(prefix):return prefix
    return n

def can_judge(reviewer, names):
    return bool(reviewer.get('vision') and all(base_name(n)!=base_name(reviewer['name']) for n in names))

def review(r, folder, judge, cancel, progress):
    kind=r['kind']
    details={'judge':judge['name'],'version':METHOD,'status':'error','called':False}
    if not can_judge(judge,[r['name']]):
        return details | {'error':'评委不支持图像或与作答模型同名，已跳过。'}
    if cancel.is_set():
        return details | {'status':'cancelled','error':'已停止评审。'}
    try:
        images=vision.frames(Path(folder)/r['image'],kind)
        if len(images)!=(1 if kind=='still' else 6):
            raise ValueError('帧数不符')
        prompt=vision.prompt(kind,r.get('challenge'))
        details.update(frames=len(images),called=True)
        res=gateway.run(judge['id'],prompt,'default',JUDGE_LIMIT,cancel,progress,images=images)
        for key in ('returned','http','stop','seconds','input_tokens','output_tokens','reasoning_tokens'):
            details[key]=res.get(key)
        if res['status']!='ok':
            return details|{'status':res['status'],'error':res.get('error') or '评委未完整作答。'}
        reply=res['text'].strip()
        # 允许一层 Markdown 包装，内部仍须是完整、字段严格匹配的 JSON。
        wrapped=re.fullmatch(r"`{3}(?:json)?[ \t]*\r?\n(.*?)\r?\n`{3}",reply,re.I|re.S)
        try: verdict=vision.parse(wrapped[1] if wrapped else reply,kind,r.get('challenge'))
        except (ValueError,TypeError,KeyError):
            return details | {'error':'评委没有返回可核对的完整分项，本项不计视觉分。'}
        details.update(verdict,status='ok')
    except Exception:
        details['error']='评审未完成。已保留测试原文，未自动重试。'
    return details

def assessment(r, judge_expected=False):
    failed=r.get('status')!='ok'
    if failed:return {'score':None,'method':'none','label':'未完成','note':r.get('error') or '未完成的请求不计入得分。'}
    if r['kind'] not in PICTURES:
        g=r.get('grade')
        if not g or not g.get('total'):
            return {'score':None,'method':'none','label':'未判分','note':'尚无可核验答案。'}
        return {'score':round(100*g['passed']/g['total'],2),'method':'objective-v2','label':'答案核验',
                'note':f"{g['passed']}/{g['total']} 项正确，格式"+('合格' if g['format_ok'] else '未通过')}
    v=r.get('review') or {}
    a=r.get('technical') or {}
    if v.get('status')=='ok' and isinstance(v.get('score'),(int,float)):
        return {'score':v['score'],'method':v['version']+'|'+v['judge'],'label':'视觉评审','note':v['comment']}
    if v.get('error') or judge_expected:
        return {'score':None,'method':'none','label':'未计视觉分','note':v.get('error') or a.get('reason') or '评委尚未完成审核。'}
    return {'score':None,'method':'technical','label':'仅技术检查','note':a.get('reason') or '通过技术检查不代表画面质量。'}

def key(r):
    return (r['kind'],r['signature'],r['round'],r['effort'],r['assessment']['method'])

def points(rows):
    buckets=collections.defaultdict(list)
    for r in rows:
        s=r['assessment']['score']
        if s is not None:buckets[r['kind']].append(s)
    avg={k:round(statistics.mean(v),2) for k,v in buckets.items()}
    return (round(statistics.mean(avg.values()),2) if avg else None,avg)

def summarize(batch):
    batch['policy']=verdict.policy(batch.get('policy'))
    reports=[]
    for i,name in enumerate(batch['names']):
        records=[r for r in batch['records'] if r['slot']==i]
        for r in records:
            r['assessment']=assessment(r, bool(batch.get('judge_name')))
        score,by_kind=points(records)
        count=sum(r['assessment']['score'] is not None for r in records)
        planned=len(batch['kinds'])*batch['rounds']
        failures=sum(r.get('status')!='ok' for r in records)
        missed=sum(bool(r.get('review',{}).get('error')) for r in records)
        formats=[r['grade']['format_ok'] for r in records if r.get('grade')]
        technical=[r['technical']['score'] for r in records if r.get('technical',{}).get('score') is not None]
        signals=[]
        ids={r['returned'] for r in records if r.get('returned')}
        if len(ids)>1:signals.append('本组返回了多个模型标识，请核对路由。')
        if len(ids)==1:
            echo=base_name(next(iter(ids)).split('/')[-1])
            if echo and base_name(name) not in echo and echo not in base_name(name):
                signals.append('回显标识与展示名称不同，可能是网关别名。')
        tokens=collections.defaultdict(set)
        for r in records:
            if r['status']=='ok' and isinstance(r.get('input_tokens'),int):
                tokens[r['signature']].add(r['input_tokens'])
        if any(len(v)>1 for v in tokens.values()):signals.append('相同题面多轮输入用量不同，请核对上游设置。')
        if failures:signals.append(f'{failures} 次作答未完成，未按错答计分。')
        if missed:signals.append(f'{missed} 次视觉评审缺失，未以技术检查分替代。')
        if formats and not all(formats):signals.append(f'{len(formats)-sum(formats)} 次格式不合格，内容分另算。')
        reports.append(dict(name=name,decision=verdict.evaluate(batch,records),score=score,by_kind=by_kind,scored=count,planned=planned,
             completed=len(records)-failures,errors=failures,signals=signals,format_total=len(formats),
             format_ok=sum(formats),technical=round(statistics.mean(technical),1) if technical else None,
             complete=count==planned and not batch.get('running'),review_failures=missed))
    batch['report']=reports
    return batch

def matched(first,second):
    a={key(r):r for r in first if r['assessment']['score'] is not None}
    b={key(r):r for r in second if r['assessment']['score'] is not None}
    pairs=sorted(a.keys()&b.keys())
    if not pairs:return None
    left=points([a[k] for k in pairs])[0]
    right=points([b[k] for k in pairs])[0]
    return dict(left=left,right=right,pairs=len(pairs),delta=round(left-right,2))
