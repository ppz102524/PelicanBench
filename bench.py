"""本机模型对照测试。启动时只读模型列表，不发送测试。"""
import datetime as dt
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
import functools
import random
import ability
import grading
import vision
import threading
import time
import webbrowser

import cases
import providers as gateway
import verdict
import demo
import preview

BASE = Path(__file__).resolve().parent
STORE = BASE / 'records'
SAMPLES = BASE / 'samples'
PROMPTS = {'motion':'生成html，内容是svg绘制鹈鹕骑自行车2D动画，不用进行测试。',
           'still':'Generate an SVG of a pelican riding a bicycle'}
KINDS = {'motion':'动态鹈鹕','scene':'随机场景动画','still':'静态鹈鹕','candy':'糖果推理','ability':'能力指纹','logic':'逻辑迷惑题','rules':'指令遵循','context':'长文检索'}
EFFORT = {'default','low','medium','high','xhigh','max'}
TOKEN = secrets.token_urlsafe(28)
lock = threading.RLock()
cancel = threading.Event()
state = {'busy':False,'id':'','stage':'','done':0,'total':0,'chars':0,'version':0,'error':''}
seen = time.monotonic()
valid_id = re.compile(r'[a-z0-9_-]{4,64}\Z')

def now():
    return dt.datetime.now().astimezone().isoformat(timespec='seconds')

def uid():
    return dt.datetime.now().strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(4)

def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',',':')).encode('utf-8', errors='replace')

def updated(**kw):
    with lock:
        state.update(kw)

def spec(kind,variant,seed=1):
    if kind in PROMPTS:
        return dict(prompt=PROMPTS[kind],limit=16384)
    if kind=='scene':return grading.picture_task(seed,variant)
    if kind=='ability':return ability.make(seed,variant)
    if kind=='candy':return dict(prompt=grading.CANDY,expected=21,limit=4096)
    return cases.make(kind, variant)

def tasks(seed):
    out={}
    for k in KINDS:
        out[k]=[]
        for n in range(3):
            q=spec(k,n,seed)
            out[k].append({'prompt':q['prompt'],'limit':q['limit']})
    return out

def save(batch):
    STORE.mkdir(exist_ok=True)
    path=STORE/(batch['id']+'.json')
    with lock:
        tmp=path.with_suffix('.tmp')
        tmp.write_bytes(dumps(batch))
        os.replace(tmp, path)
        state['version']+=1

def load(bid):
    if not isinstance(bid,str) or not valid_id.fullmatch(bid):
        raise ValueError('记录名无效。')
    for folder in (STORE,SAMPLES):
        f=folder/(bid+'.json')
        if f.is_file():
            with lock:
                b=json.loads(f.read_bytes())
            if b.get('id')==bid and isinstance(b.get('records'),list):
                if b.get('running') and not (state['busy'] and bid==state['id']):
                    b.update(running=False,interrupted=True)
                return b
    raise ValueError('没有找到这次测试。')

def history():
    items=[]
    for d in (STORE,SAMPLES):
        for f in d.glob('*.json'):
            try:
                b=load(f.stem)
                items.append({k:b.get(k) for k in ('id','created','names','kinds','rounds','effort','origin','running','interrupted','planned') } |
                    {'count':len(b['records']),'failures':sum(r['status']!='ok' for r in b['records']),
                     'states':[p.get('decision',{}).get('status') for p in b.get('report',[])],
                     'scores':[p['score'] if p['complete'] else None for p in b.get('report',[])]})
            except (OSError,ValueError,KeyError,TypeError):
                continue
    return sorted(items,key=lambda b:b['created'],reverse=True)

def sort_models(rows):
    favorite=gateway.SETTINGS.get('preferred_model')
    return sorted(rows,key=lambda a:(a['name']!=favorite,))

def model_list():
    d=gateway.discover()
    if d['source'] not in ('live','demo','configured'):raise ValueError(d['issue'] or '无法获取实时模型列表。')
    return sort_models(d['models'])

def info():
    d=gateway.discover()
    seed=secrets.randbelow(900000)+100000
    models=sort_models(d['models'])
    live=d['source'] in ('live','demo','configured')
    issue=d['issue']
    if d['source']=='fallback' and models:issue+=' 下拉框展示本机旧配置，恢复实时连接前不能发起测试。'
    elif live and not models:issue='当前网关没有公开可选模型。请在 Magpie 检查模型的启用状态和当前密钥权限。'
    favorites=gateway.SETTINGS
    return dict(models=models,issue=issue,source=d['source'],live=live,kinds=KINDS,seed=seed,
                provider=gateway.LABEL,preferredJudge=favorites.get('preferred_judge',''),
                effort=favorites.get('effort','default'),policy=verdict.policy(),
                tasks=tasks(seed),history=history(),state=dict(state))

def prepare(config):
    selected=config.get('models')
    kinds=config.get('kinds')
    rounds=config.get('rounds')
    effort=config.get('effort')
    def check_list(values,allowed,cap):
        return isinstance(values,list) and 1<=len(values)<=cap and all(isinstance(v,str) and v in allowed for v in values) and len(values)==len(set(values))
    rows={m['id']:m for m in model_list()}
    if not check_list(selected,rows,2) or not check_list(kinds,KINDS,len(KINDS)):
        raise ValueError('所选模型或题型不可用，请先刷新模型。')
    if type(rounds)!=int or rounds not in (1,3) or not isinstance(effort,str) or effort not in EFFORT:
        raise ValueError('轮次或推理档位有误。')
    seed=config.get('seed',1)
    if type(seed)!=int or not 1<=seed<=999999:raise ValueError('题目种子应为 1 到 999999。')
    names=[rows[m]['name'] for m in selected]
    if any(rows[m].get('judge_only') for m in selected):
        raise ValueError('此选项仅供评审。')
    simulated=all(rows[m].get('demo') for m in selected)
    if simulated and set(kinds)&{'scene','still'}:raise ValueError('演示模式仅提供动态鹈鹕和客观题。')
    rules=verdict.policy(config.get('policy'))
    review_id=config.get('judge','')
    if not isinstance(review_id,str):raise ValueError('评委选择无效。')
    reviews=len(selected)*len(set(kinds)&grading.PICTURES)*rounds if review_id else 0
    if review_id and (not reviews or review_id not in rows or review_id in selected or not grading.can_judge(rows[review_id],names)):
        raise ValueError('请选择与待测型号不同且支持图片的评委。')
    if review_id and config.get('judgeName')!=rows[review_id]['name']:
        raise ValueError('评委名称已变化，请刷新模型并重新确认。')
    if config.get('names',names)!=names:raise ValueError('模型名称已变化，请刷新后重新选择。')
    planned=len(selected)*len(kinds)*rounds
    if type(config.get('confirmed'))!=int or config['confirmed']!=planned+reviews:
        raise ValueError('调用次数已变化，请重新核对。')
    return dict(id=uid(),created=now(),origin='离线演示' if simulated else gateway.LABEL,names=names,model_ids=selected,seed=seed,
           policy=rules,route=gateway.ROUTE,demo=simulated,
           kinds=kinds,rounds=rounds,effort=effort,planned=planned,running=True,
           judge_name=rows[review_id]['name'] if review_id else '',judge_id=review_id,review_limit=reviews,
           records=[],interrupted=False),selected

def record(kind,variant,slot,batch,q,response,started):
    return {'id':uid(),'kind':kind,'round':variant+1,'slot':slot,'name':batch['names'][slot],
            'effort':batch['effort'],'prompt':q['prompt'],'limit':q['limit'],
            'signature':hashlib.sha256(q['prompt'].encode()).hexdigest()[:12],
            'started':started,'rating':{},'challenge':q.get('challenge'),**response}

def finish_record(r,q,folder):
    if r['status']!='ok':
        return
    if not r.get('text','').strip():
        r.update(status='error',error='调用未返回文本，未计分。')
    elif r['kind'] in grading.PICTURES:
        target=folder/(r['id']+'.webp')
        try:
            # Check the source before launching a renderer. For each screenshot only the pixels are retained.
            source=vision.audit(r['text'],r['kind'],None,r.get('challenge'))
            if source['score']==0:
                r['technical']=source
                r['preview_error']=source['reason']
                return
            r['visual']=demo.render(target) if r.get('demo') else preview.render(r['text'],r['kind'],target)
            r['image']=target.name
        except ValueError as exc:
            r['preview_error']=str(exc)
        except Exception:
            r['preview_error']='本机预览组件不可用，模型回答已保存。'
        try:
            r['technical']=vision.audit(r['text'],r['kind'],target if r.get('image') else None,r.get('challenge'))
        except Exception:r['preview_error']='未能分析预览，已保留原文。'
    else:
        try:
            if r['kind']=='ability':r['grade']=ability.grade(q['expected'],r['text'])
            elif r['kind']=='candy':r['grade']=grading.candy_grade(r['text'])
            else:r['grade']=cases.grade(r['kind'],q['expected'],r['text'])
        except Exception:
            r['grading_error']='本次评分未完成，已保留原文。'

def run_review(batch,r):
    if not batch.get('judge_id') or r['kind'] not in grading.PICTURES or r['status']!='ok' or cancel.is_set():
        return
    if not r.get('technical',{}).get('valid'):
        r['review']={'status':'invalid','error':'未通过技术检查，已跳过看图请求。','called':False}
        return
    try:
        judge=next(j for j in model_list() if j['id']==batch['judge_id'] and j['name']==batch['judge_name'])
    except (ValueError,StopIteration,RuntimeError):
        r['review']={'status':'error','error':'评委已不可用，本次跳过。','called':False}
        return
    if batch.get('demo'):
        r['review']=demo.judge(r,judge['name'])
        return
    updated(stage='正在看图评分 · '+judge['name'],chars=0,started=time.time())
    r['review']=grading.review(r,STORE,judge,cancel,lambda n:updated(chars=n))

def run_batch(batch,selected):
    try:
        for ri in range(batch['rounds']):
            for kind in batch['kinds']:
                q=spec(kind,ri,batch['seed'])
                # 同一轮同题，轮次交替先后顺序。
                order=list(range(len(selected)))
                if ri%2: order.reverse()
                for slot in order:
                    if cancel.is_set():return
                    alias=selected[slot]
                    if {m['id']:m['name'] for m in model_list()}.get(alias)!=batch['names'][slot]:
                        raise RuntimeError('模型配置已变化，本轮停止。')
                    updated(stage=f"第 {ri+1} 轮 · {KINDS[kind]} · {batch['names'][slot]}",
                            chars=0,started=time.time())
                    at=now()
                    result=demo.respond(q,kind,alias) if batch.get('demo') else gateway.run(alias,q['prompt'],batch['effort'],q['limit'],cancel,lambda n:updated(chars=n))
                    r=record(kind,ri,slot,batch,q,result,at)
                    if kind in grading.PICTURES and r['status']=='ok':
                        updated(stage='正在离线生成预览 · '+batch['names'][slot],chars=0)
                    batch['records'].append(r)
                    save(batch)
                    finish_record(r,q,STORE)
                    run_review(batch,r)
                    grading.summarize(batch)
                    updated(done=len(batch['records']))
                    save(batch)
                    if r.get('http') in (401,403,429):
                        updated(error='认证或限流异常，已暂停后续请求。')
                        return
    except Exception:
        updated(error='测试中断。请检查 Magpie 连接、模型配置和文件夹写入权限。')
    finally:
        batch['running']=False
        batch['interrupted']=cancel.is_set() or len(batch['records'])<batch['planned']
        try: save(grading.summarize(batch))
        finally: updated(busy=False,stage='',chars=0)

def start(config):
    with lock:
        if state['busy']:raise ValueError('已有测试正在运行。')
        b,sel=prepare(config)
        if not b['demo'] and set(b['kinds']) & grading.PICTURES:
            # Check local dependencies before incurring generation costs.
            preview.runtime()
        cancel.clear()
        save(b)
        updated(busy=True,id=b['id'],stage='准备请求',started=time.time(),done=0,total=b['planned'],chars=0,error='')
        threading.Thread(target=run_batch,args=(b,sel),daemon=True).start()
        return {'id':b['id']}

def rate(config):
    with lock:
        batch=load(config.get('id'))
        if batch.get('running'):raise ValueError('请等这组测试完成后再保存观察记录。')
        vals=config.get('rating')
        r=next((r for r in batch['records'] if r['id']==config.get('record')),None)
        if not r or not isinstance(vals,dict) or r['kind'] not in PROMPTS or not all(
            k in ('bird','bike','grip','feet','wheel','ride') and v in ('yes','no','na') for k,v in vals.items()):
            raise ValueError('观察项目有误。')
        r['rating']=vals
        if batch['origin']=='历史样本':
            f=STORE/(batch['id']+'.ratings')
            STORE.mkdir(exist_ok=True)
            marks=json.loads(f.read_bytes()) if f.is_file() else {}
            marks[r['id']]=vals
            f.write_bytes(dumps(marks))
        else:save(batch)
        return {'saved':True}

@functools.lru_cache(maxsize=48)
def cached_technical(bid,rid,stamp):
    row=next(s for s in load(bid)['records'] if s['id']==rid)
    name=row.get('image','')
    if not re.fullmatch(r'[a-z0-9_-]{4,64}\.(webp|png)',name):return None
    image=next((d/name for d in (STORE,SAMPLES) if (d/name).is_file()),None)
    return vision.audit(row['text'],row['kind'],image,row.get('challenge'))

def scored(bid):
    b=load(bid)
    for r in b['records']:
        if r['kind'] in grading.PICTURES and r.get('image') and 'technical' not in r:
            try:r['technical']=cached_technical(bid,r['id'],r.get('started'))
            except Exception:pass
    if b.get('origin')=='历史样本' and b['records']:
        for path in sorted(SAMPLES.glob(bid+'*.review')):
            if not path.name.startswith((bid+'.',bid+'-')):continue
            attempt=json.loads(path.read_bytes())
            row=b['records'][0]
            if attempt.get('status')=='ok':
                row['review']=attempt
                b['judge_name']=attempt['judge']
            else:row['previous_review']=attempt
    return grading.summarize(b)

def view(bid):
    b=scored(bid)
    f=STORE/(bid+'.ratings')
    if f.is_file():
        marks=json.loads(f.read_bytes())
        for r in b['records']:r['rating']=marks.get(r['id'],{})
    if len(b['names'])==2:
        b['comparison']=grading.matched(*[[r for r in b['records'] if r['slot']==s] for s in range(2)])
    if not b.get('running'):
        prior=[p for p in history() if p['id']!=bid and not p['running'] and p['created']<b['created'] and p['effort']==b['effort'] and set(p['kinds'])&set(b['kinds'])]
        for i,item in enumerate(b['report']):
            current=[r for r in b['records'] if r['slot']==i]
            candidates=[]
            for p in [p for p in prior if item['name'] in p['names']][:25]:
                old=scored(p['id'])
                if old.get('route','magpie')!=b.get('route','magpie') or bool(old.get('demo'))!=bool(b.get('demo')):continue
                slot=old['names'].index(item['name'])
                if old.get('model_ids') and b.get('model_ids') and old['model_ids'][slot]!=b['model_ids'][i]:continue
                rows=[r for r in old['records'] if r['slot']==slot]
                if b.get('judge_id') and old.get('judge_id') and b['judge_id']!=old['judge_id']:
                    rows=[r for r in rows if r['kind'] not in grading.PICTURES]
                match=grading.matched(current,rows)
                if not match:continue
                candidates.append((match,p,rows))
                if match['pairs']==item['planned']:break
            if candidates:
                match,p,rows=max(candidates,key=lambda entry:entry[0]['pairs'])
                item['baseline']=dict(id=p['id'],when=p['created'],**match)
                item['declines']=verdict.trend(current,rows,b['policy']['drop'],grading.key)
                for r in current:
                    other=next((x for x in rows if grading.key(x)==grading.key(r) and x['status']=='ok'),None)
                    if not other or r['status']!='ok':continue
                    if r.get('returned') and other.get('returned') and r['returned']!=other['returned']:
                        item['signals'].append('同题接口回显型号与上次不同。')
                    if r.get('input_tokens') and other.get('input_tokens') and r['input_tokens']!=other['input_tokens']:
                        item['signals'].append('同题输入用量与上次不同。')
                item['signals']=list(dict.fromkeys(item['signals']))
    return b

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def reply(self,data,mime='application/json',status=200):
        body=data if isinstance(data,bytes) else dumps(data)
        self.send_response(status)
        self.send_header('Content-Type',mime+('; charset=utf-8' if not mime.startswith('image/') else ''))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'")
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        try:self.wfile.write(body)
        except (ConnectionResetError,BrokenPipeError,ConnectionAbortedError):pass

    def allowed(self):
        return self.headers.get('Host')==self.server.address and self.headers.get('Sec-Fetch-Site','none') in ('same-origin','none')

    def do_GET(self):
        if not self.allowed():return self.reply({},status=403)
        if self.path=='/':
            page=(BASE/'assets/index.html').read_text(encoding='utf8').replace('__TOKEN__',TOKEN)
            return self.reply(page.encode(),'text/html')
        if self.path=='/demo.webp':return self.reply((BASE/'assets/demo.webp').read_bytes(),'image/webp')
        if self.path=='/icon.png':return self.reply((BASE/'assets/model-check.png').read_bytes(),'image/png')
        if self.path in ('/app.js','/app.css'): 
            return self.reply((BASE/'assets'/self.path[1:]).read_bytes(),'text/javascript' if self.path.endswith('.js') else 'text/css')
        if re.fullmatch(r'/media/[a-z0-9_-]{4,64}\.(webp|png)',self.path):
            name=self.path.split('/')[-1]
            for d in (STORE,SAMPLES):
                if (d/name).is_file():return self.reply((d/name).read_bytes(),'image/'+name.split('.')[-1])
        return self.reply({},status=404)

    def do_POST(self):
        global seen
        if not self.allowed() or self.headers.get('Origin')!='http://'+self.server.address or self.headers.get('X-Session')!=TOKEN:
            return self.reply({},status=403)
        seen=time.monotonic()
        try:
            count=int(self.headers.get('Content-Length','0'))
            if not 0<count<=12000 or self.headers.get_content_type()!='application/json':raise ValueError('请求格式错误。')
            data=json.loads(self.rfile.read(count))
            if not isinstance(data,dict):raise ValueError('参数有误。')
            match self.path:
                case '/info':result=info()
                case '/tasks':
                    seed=data.get('seed')
                    if type(seed)!=int or not 1<=seed<=999999:raise ValueError('题目种子无效。')
                    result=tasks(seed)
                case '/history':result=history()
                case '/state':result=dict(state)
                case '/load':result=view(data.get('id'))
                case '/start':result=start(data)
                case '/rate':result=rate(data)
                case '/stop':
                    if state['busy'] and data.get('id')==state['id']:
                        cancel.set();updated(stage='正在停止，已发出的请求可能计费。')
                    result=dict(state)
                case '/exit':
                    if state['busy']:raise ValueError('请先停止当前测试。')
                    result={'exit':True}
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                case _:return self.reply({},status=404)
            self.reply(result)
        except (RuntimeError, ValueError) as exc:self.reply({'error':str(exc)[:140]},status=400)
        except Exception:self.reply({'error':'本机读取或写入失败，请检查记录和文件权限。'},status=500)

def create_server():
    httpd=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    httpd.address='127.0.0.1:'+str(httpd.server_port)
    return httpd

def serve(open_browser=True):
    with create_server() as httpd:
        url='http://'+httpd.address+'/'
        def idle():
            while True:
                time.sleep(12)
                if not state['busy'] and time.monotonic()-seen>240:
                    httpd.shutdown()
                    return
        threading.Thread(target=idle,daemon=True).start()
        if sys.stdout is not None:print("PelicanBench  "+url,flush=True)
        if open_browser and not webbrowser.open(url) and os.name=="nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0,'请用浏览器打开  '+url,'模型对照测试',0)
        httpd.serve_forever()

if __name__=='__main__':
    serve()
