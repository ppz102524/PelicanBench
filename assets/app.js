'use strict';
const $=id=>document.getElementById(id), esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const labels={default:'跟随模型',low:'低',medium:'中',high:'高',xhigh:'很高',max:'最高'}
const notes={scene:'随机场景和 6 位校验码',candy:'固定糖果题 · 核对最终答案',ability:'12 道随机题 · 分三档难度',motion:'社区原题 · 看脚踏和车轮联动',logic:'5 道变式题 · 摸糖、排程等',rules:'筛选、排序和汇总样品数据',context:'342 行记录 · 检索并追踪关联',still:'英文原题 · 单张 SVG'}
const token=document.querySelector('meta[name=session]').content
let info, batch, other, kind, round=1, blind=false, order=[], running=false, version=-1, following='', snackTimer, lastError='', loading=false, lastStatus
async function api(path,data={}){
 const r=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Session':token},body:JSON.stringify(data)})
 const x=await r.json(); if(!r.ok)throw Error(x.error||'请重新打开工具。'); return x
}
function toast(text){$('snack').textContent=text;$('snack').hidden=false;clearTimeout(snackTimer);snackTimer=setTimeout(()=>$('snack').hidden=true,3800)}
function notify(e){toast(e instanceof TypeError?'本机工具连接已关闭，请双击启动文件重新打开。':e.message)}
window.addEventListener('unhandledrejection',e=>{e.preventDefault();notify(e.reason)})
function modal(title,html,large=false){
 $('modalTitle').textContent=title;$('modal').innerHTML=html;$('dlg').classList.toggle('large',large)
 if(!$('dlg').open)$('dlg').showModal();$('dlg').scrollTop=0
}
$('close').onclick=()=>$('dlg').close()
$('dlg').onclick=e=>{if(e.target===$('dlg')&&(e.clientX<$('dlg').getBoundingClientRect().left||e.clientX>$('dlg').getBoundingClientRect().right))$('dlg').close()}
function download(name,body,type='text/plain'){
 const url=URL.createObjectURL(new Blob([body],{type:type+';charset=utf-8'})),a=document.createElement('a')
 a.download=name;a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000)
}
function code(title,text,filename='测试题目.txt'){
 modal(title,'<pre>'+esc(text)+'</pre><div class="row"><small>纯文本展示，不会执行代码。</small><div class="actions"><button id="save">保存文本</button><button class="primary" id="copy">复制</button></div></div>')
 $('copy').onclick=async()=>{await navigator.clipboard.writeText(text);$('copy').textContent='已复制'}
 $('save').onclick=()=>download(filename,text)
}
function getKinds(){return [...document.querySelectorAll('#tasks input:checked')].map(n=>n.value)}
const artKeys=['scene','motion','still']
const shortName=s=>s.split(' · ')[0].toLowerCase().replace(/[^a-z0-9\u4e00-\u9fff]/gu,'')
const family=s=>shortName(s).match(/^(gpt|gemini|claude|grok|deepseek|qwen|kimi|glm|mistral)/)?.[0]||shortName(s)
function modelName(id){return info.models.find(x=>x.id===id)?.name||''}
let preferJudge=null,seedSeq=0
const policy=()=>Object.fromEntries(['visual','objective','drop'].map(k=>[k,Number($(k+'Gate').value)]))
function setPolicy(values){for(const k of ['visual','objective','drop'])$(k+'Gate').value=values[k]}
function isDemo(){return info.source==='demo'}
function config(){
 const models=[$('one').value,$('two').value].filter(Boolean),kinds=getKinds(),rounds=Number($('rounds').value),effort=$('effort').value
 const visuals=kinds.filter(k=>artKeys.includes(k)).length
 const judge=visuals?$('judge').value:'',reviews=judge?visuals*models.length*rounds:0
 return {models,policy:policy(),names:models.map(modelName),kinds,rounds,effort,judge,judgeName:modelName(judge),reviews,seed:info.seed,confirmed:models.length*kinds.length*rounds+reviews}
}
function judgeOptions(){
 const chosen=[$('one').value,$('two').value].filter(Boolean).map(modelName)
 const options=info.models.filter(m=>m.vision&&!chosen.some(n=>shortName(n)===shortName(m.name)))
 const rank=m=>(m.name===info.preferredJudge?-100:0)+(chosen.some(n=>family(n)===family(m.name))?20:0)
 options.sort((a,b)=>rank(a)-rank(b))
 $('judge').innerHTML=options.map(m=>'<option value="'+esc(m.id)+'">'+esc(m.name)+'</option>').join('')+'<option value="">仅本地检查，不调用看图模型</option>'
 if(preferJudge===''||options.some(m=>m.id===preferJudge))$('judge').value=preferJudge
}
function update(){
 for(let opt of $('two').options)opt.disabled=!!opt.value&&opt.value===$('one').value
 if($('one').value&&$('two').value===$('one').value){$('two').value='';judgeOptions()}
 const c=config(),n=c.confirmed,alerts=[]
 for(const btn of document.querySelectorAll('[data-plan]')){
   const ks=plans[btn.dataset.plan],active=c.kinds.length===ks.length&&ks.every(k=>c.kinds.includes(k))
   btn.classList.toggle('on',active);btn.setAttribute('aria-pressed',String(active))
 }
 if(c.names.length===2&&shortName(c.names[0])!==shortName(c.names[1]))alerts.push('型号不同，只能做横向比较。')
 if(c.models.some(id=>{const m=info.models.find(x=>x.id===id);return c.effort!=='default'&&m?.efforts?.length&&!m.efforts.includes(c.effort)}))alerts.push('所选模型未声明支持当前档位，建议选“跟随模型”。')
 $('match').textContent=alerts.join(' ')
 $('judgeBox').hidden=!c.kinds.some(k=>artKeys.includes(k))
 $('judgeTip').textContent=isDemo()?'示例评委返回预设成绩，无网络请求。':c.judge?(c.names.some(n=>family(n)===family(c.judgeName))?'与作图模型同厂商，可另选跨厂商评委。':'仅发送匿名预览和评分标准。'):'没有看图评审时，绘图项目将显示证据不足。'
 $('seedBox').hidden=!c.kinds.some(k=>['scene','ability'].includes(k))
 $('estimate').textContent=(n-c.reviews)+' 次作答'+(c.reviews?' ＋ 最多 '+c.reviews+' 次看图评审':'')+'　·　'+c.rounds+' 轮'
 $('go').textContent='开始测试　·　'+(c.reviews?'最多 ':'')+n+' 次调用'
 $('gateLabel').textContent='通过线　绘图 ≥ '+c.policy.visual+' 分 · 糖果 21 颗'
 const valid=Object.values(c.policy).every(v=>Number.isInteger(v)&&v>0&&v<=100)
 if(isDemo()){$('go').textContent='运行离线演示';$('estimate').textContent='预设样例　·　不调用模型'}
 $('go').disabled=!valid||running||!n||!info.live||!$('one').value||(!$('seedBox').hidden&&Number($('seed').value)!==info.seed)
}
function fillModels(){
 let a=$('one').value,b=$('two').value
 const options=info.models.filter(m=>!m.judge_only).map(m=>'<option value="'+esc(m.id)+'">'+esc(m.name)+'</option>').join('')
 $('one').innerHTML=options||'<option value="">未检测到模型</option>'
 $('two').innerHTML='<option value="">不加对照，只测一款</option>'+options
 if(modelName(a))$('one').value=a
 else if(a){$('one').insertAdjacentHTML('afterbegin','<option value="">原模型已移除，请重新选择</option>');$('one').value=''}
 if(modelName(b))$('two').value=b
 $('net').textContent=info.live?(isDemo()?'离线演示':info.source==='live'?'Magpie 已连接':'自定义 API'):'连接未就绪';$('net').classList.toggle('good',info.live)
 $('catalog').textContent=({live:'实时',demo:'演示',configured:'配置',fallback:'缓存'}[info.source]||'未连接')+' · '+info.models.filter(m=>!m.judge_only).length+' 个'
 $('warning').hidden=!info.issue;$('warning').textContent=info.issue
 $('billing').textContent=isDemo()?'当前为离线示例。接入模型请看「怎么测」。':'通过'+info.provider+' 发送，按所选渠道计费。'
 $('controls').disabled=running
 $('seed').value=info.seed
 judgeOptions();update()
}
const plans={quick:['motion','candy'],art:['motion'],full:['scene','ability','candy','rules','context','logic']}
function choose(ks){for(let n of document.querySelectorAll('#tasks input'))n.checked=ks.includes(n.value);update()}
async function changeSeed(seed){
 const id=++seedSeq
 if(!Number.isInteger(seed)||seed<1||seed>999999){toast('请输入 1 到 999999 之间的整数。');update();return}
 $('go').disabled=true
 const data=await api('tasks',{seed})
 if(id!==seedSeq)return
 info.tasks=data;info.seed=seed;$('seed').value=seed;update()
}
function tasks(){
 $('tasks').innerHTML=Object.entries(info.kinds).map(([key,value])=>'<div class="pickrow"><label title="'+esc(notes[key])+'"><input type="checkbox" value="'+key+'" '+(plans.quick.includes(key)?'checked':'')+'><div><strong>'+value+'</strong><small>'+notes[key]+'</small></div></label><button type="button" class="link" data-prompt="'+key+'">看题</button></div>').join('')
 if(isDemo()){
   for(const k of ['scene','still'])document.querySelector('#tasks input[value="'+k+'"]').closest('.pickrow').hidden=true
   document.querySelector('[data-plan="full"]').hidden=true
 }
 for(const k of ['visual','objective','drop'])$(k+'Gate').oninput=update
 $('defaults').onclick=()=>{setPolicy(info.policy);update()}
 $('tasks').onclick=e=>{const k=e.target.dataset.prompt;if(k)code(info.kinds[k]+' · 第 1 轮',info.tasks[k][0].prompt)}
 $('controls').onchange=e=>{
   if(e.target.id==='judge')preferJudge=$('judge').value
   if(['one','two'].includes(e.target.id))judgeOptions()
   if(e.target.id==='seed')changeSeed(Number(e.target.value))
   update()
 }
 $('seed').oninput=()=>update()
 $('newSeed').onclick=()=>changeSeed(Math.floor(Math.random()*900000)+100000)
 $('pick').onclick=()=>choose(['logic','rules','context'])
 document.querySelector('.presets').onclick=e=>{
   const plan=e.target.dataset.plan
   if(plan)choose(plans[plan])
 }
}
$('refresh').onclick=async()=>{
 const old=info.models.map(m=>m.id),before=info.seed
 $('refresh').disabled=true
 try{
  const refreshed=await api('info')
  info={...refreshed,seed:before,tasks:info.tasks}
  fillModels()
  const added=info.models.filter(m=>!old.includes(m.id)).length
  toast(isDemo()?'演示数据已就绪。':info.source==='configured'?'已加载配置列表。修改本地配置后请重新启动。':info.live?'已同步 '+info.models.length+' 个模型，本次新增 '+added+' 个。':'连接未就绪，请检查设置。')
 }finally{$('refresh').disabled=false}
}
$('go').onclick=()=>{
 const c=config(),n=c.confirmed,max=c.models.length*c.rounds*c.kinds.reduce((s,k)=>s+info.tasks[k][0].limit,0)+4096*c.reviews
 if(isDemo()){
   return submitBatch(c)
 }
 const detail=c.reviews?'<p>看图评委　<strong>'+esc(c.judgeName)+'</strong></p><p>每幅通过检查的作品会发送匿名预览和评分标准，静图 1 张，动画最多 6 帧。该评委也会消耗渠道额度。</p>':''
 modal('确认这组测试','<p>连接方式　'+esc(info.provider)+'</p><p>'+c.names.map(esc).join('<br>')+'</p><p>'+c.kinds.map(v=>info.kinds[v]).join('、')+'　·　'+labels[c.effort]+'　·　'+c.rounds+' 轮</p>'+detail+'<p><strong>'+(n-c.reviews)+' 次作答'+(c.reviews?' ＋ 最多 '+c.reviews+' 次评审':'')+'</strong>，总输出上限 '+max.toLocaleString()+' token。费用以渠道实际用量为准。</p><p class="muted">同轮双方同题，新对话，不调用工具。评审失败不自动更换渠道或重试。档位是否生效由渠道决定。</p><div class="row"><button id="back">返回修改</button><button class="primary" id="confirm">发送'+(c.reviews?'至多':'')+' '+n+' 次请求</button></div>')
 $('back').onclick=()=>$('dlg').close()
 $('confirm').onclick=()=>submitBatch(c)
}
async function submitBatch(c){
  if($('confirm'))$('confirm').disabled=true
  $('go').disabled=true
  try{const x=await api('start',c);$('dlg').close();following=x.id;lastError='';await show(x.id);await poll();document.querySelector('.work').scrollIntoView({block:'start'})}
  catch(e){$('dlg').close();notify(e);update()}
}

$('stop').onclick=async()=>{if(lastStatus?.busy){await api('stop',{id:lastStatus.id});$('stop').disabled=true;$('stop').textContent='正在停止…'}}
$('quit').onclick=async()=>{
 if(running){toast('请先停止当前测试。');return}
 await api('exit');clearInterval(timer);document.body.innerHTML='<main><section><h2>本机服务已退出</h2><p>结果已保存在本机，可以关闭此标签页。</p></section></main>'
}
function date(s){return (s||'').slice(0,16).replace('T',' ')}
function imageURL(r){return '/media/'+encodeURIComponent(r.image)}
function entries(){
 const all=[batch,other].filter(Boolean),norm=[]
 for(let j=0;j<all.length;j++){
  const b=all[j];for(let slot=0;slot<b.names.length;slot++){
   const r=b.records.find(a=>a.kind===kind&&a.round===round&&a.slot===slot)
   norm.push({r,b,slot,num:j,name:b.names[slot],idx:norm.length})
  }
 }
 if(blind&&order.length===norm.length)return order.map(i=>norm[i])
 return norm
}
function displayName(x,index){return blind?'样本 '+String.fromCharCode(65+index):x.name}
function openHistory(compare){
 api('history').then(list=>{
  info.history=list;$('num').textContent=list.length
  const filtered=list.filter(b=>!compare||b.id!==batch.id&&b.kinds.some(k=>batch.kinds.includes(k)))
  const html=filtered.map(b=>'<button class="record" data-bid="'+esc(b.id)+'"><strong>'+esc(b.names.join(' / '))+'</strong><small>'+date(b.created)+'　·　'+b.kinds.map(k=>info.kinds[k]).join(' / ')+'　·　'+labels[b.effort]+'　·　'+b.count+'/'+b.planned+' 次'+(b.scores?.length&&b.scores.every(s=>s!=null)?'　·　'+b.scores.join(' / ')+' 分':'')+(b.states?.every(s=>s&&s!=='running')?'　·　'+b.states.map(s=>statusText[s]).join(' / '):'')+(b.running?'　进行中':b.interrupted?'　已中断':'')+(b.failures?'　异常 '+b.failures+' 次':'')+'</small></button>').join('')
  modal(compare?'加入一组同题记录':'本机测试记录',(compare?'<p class="muted">仅列出有共同题型的记录。同模型、同档位、同轮次的结果更有参考价值。</p>':'')+(html||'<p>还没有匹配的记录。可在左侧重测同一题。</p>'))
  $('modal').onclick=async e=>{
   const id=e.target.closest('[data-bid]')?.dataset.bid
   if(!id)return
   $('modal').onclick=null;$('dlg').close();following=''
   if(compare){other=await api('load',{id});kind=batch.kinds.find(k=>other.kinds.includes(k));round=1;blind=false;draw()}
   else {await show(id);if(batch.running)following=id}
   document.querySelector('.work').scrollIntoView({block:'start'})
  }
 })
}
$('history').onclick=()=>openHistory(false)
$('pair').onclick=()=>{if(other){other=null;blind=false;draw()}else openHistory(true)}
$('reuse').onclick=async()=>{
 const b=batch
 if(!b||running||blind||other||!info.live||b.names.length>2)return
 const resolve=(name,id)=>{const options=info.models.filter(m=>m.name===name&&(!id||m.id===id));return options.length===1?options[0]:null}
 const choices=b.names.map((name,i)=>resolve(name,b.model_ids?.[i]))
 const judge=b.judge_name?resolve(b.judge_name,b.judge_id):null
 if(choices.some(m=>!m)||b.judge_name&&!judge?.vision){toast('原模型或评委已不在当前列表，请刷新模型并手动选择。');return}
 if(b.seed&&b.seed!==info.seed){await changeSeed(b.seed);if(info.seed!==b.seed)return}
 $('one').value=choices[0].id;$('two').value=choices[1]?.id||''
 $('effort').value=b.effort;$('rounds').value=String(b.rounds)
 setPolicy(b.policy||info.policy)
 preferJudge=judge?.id??(b.kinds.some(k=>artKeys.includes(k))?'':null)
 judgeOptions();choose(b.kinds)
 window.scrollTo({top:0,behavior:'smooth'})
 toast('已填入原条件，核对后再开始。')
}
$('home').onclick=async()=>{if(running){following=lastStatus.id;await show(following)}window.scrollTo({top:0,behavior:'smooth'})}
$('export').onclick=()=>{if(batch)download('模型对照-'+batch.id+'.json',JSON.stringify(other?[batch,other]:batch,null,2),'application/json')}
async function show(id){
 const b=await api('load',{id})
 batch=b;other=null;kind=b.kinds[0];round=1;blind=false;draw()
}
function commonScore(rows){
 const usable=x=>x.b.records.filter(r=>r.slot===x.slot&&r.assessment?.score!=null)
 const key=r=>JSON.stringify([r.kind,r.signature,r.round,r.effort,r.assessment.method])
 const [a,b]=rows.map(usable),index=new Map(b.map(r=>[key(r),r]))
 const pairs=a.filter(r=>index.has(key(r))).map(r=>[r,index.get(key(r))])
 const avg=arr=>arr.reduce((s,v)=>s+v,0)/arr.length
 function score(i){
   const ks=Array.from(new Set(pairs.map(p=>p[i].kind)))
   return +avg(ks.map(k=>+avg(pairs.filter(p=>p[i].kind===k).map(p=>p[i].assessment.score)).toFixed(2))).toFixed(2)
 }
 return pairs.length?{left:score(0),right:score(1),pairs:pairs.length}:null
}
const statusText={pass:'通过',fail:'未通过',incomplete:'证据不足',running:'测评中'}
function outcome(p,b){
 const d=p.decision
 if(!d||d.status==='running')return ''
 const value=x=>x.score==null?'未评分':x.kind==='candy'?(x.score===100?'答对 21 颗':'回答错误'):(x.score+' 分'+(x.score<x.threshold?' < ':' ≥ ')+x.threshold+' 分')
 const label=x=>esc(info.kinds[x.kind])+(b.rounds>1?' · 第 '+x.round+' 轮':'')
 const problem=(x,missing)=>'<button class="problem" data-goto="'+esc(x.kind)+'" data-r="'+x.round+'"><strong>'+label(x)+'　'+(missing?'待核验':value(x))+'</strong><span>'+esc(x.reason)+'</span></button>'
 const section=(list,missing)=>list.length?'<div class="faults '+(missing?'unknown':'')+'"><b>'+(missing?'未能评分':'未通过项目')+' · '+list.length+'</b>'+list.map(x=>problem(x,missing)).join('')+'</div>':''
 const lines=d.items.map(x=>'<div class="auditline"><span>'+label(x)+'</span><span>'+value(x)+'</span><b>'+({pass:'通过',fail:'未通过',missing:'待核验'}[x.status])+'</b></div>').join('')
 const audit='<details class="criteria"><summary>逐项结果　'+d.passed+' / '+d.items.length+' 通过</summary>'+lines+'<p>每轮单独判定。绘图还需通过关键特征检查，糖果题须答最少 21 颗。</p></details>'
 const decline=(p.declines||[]).map(x=>'<div class="trend"><strong>疑似退化 · '+esc(info.kinds[x.kind])+'</strong>　'+x.before+' → '+x.after+' 分，平均下降 '+x.drop+' 分。'+x.rounds+' 轮中有 '+x.losses+' 轮比'+(x.fixed?'上次均分':'上次对应轮次')+'低至少 '+x.threshold+' 分。建议换时段复测并核对渠道。</div>').join('')
 return section(d.failed,false)+section(d.missing,true)+decline+audit
}
$('scoreboard').onclick=e=>{
 const button=e.target.closest('[data-goto]')
 if(!button)return
 const k=button.dataset.goto,n=Number(button.dataset.r)
 if(other&&(!batch.kinds.includes(k)||!other.kinds.includes(k)||n>Math.min(batch.rounds,other.rounds))){toast('请单独打开这份记录查看该轮。');return}
 kind=k;round=n;draw();$('tools').scrollIntoView({behavior:'smooth'})
}
function scoreboard(rows){
 if(blind)return ''
 const panels=rows.map(({b,slot,name})=>{
  const p=b.report[slot],prev=p.baseline
  const label=p.complete?'最终成绩':b.running?'正在测试':p.scored?'已评均分':p.technical!=null&&!b.judge_name?'仅技术检查':'暂无成绩'
  const values=Object.entries(p.by_kind).map(([k,v])=>'<span>'+esc(info.kinds[k])+' <b>'+v+'</b></span>').join('')
  const single=b.records.find(r=>r.slot===slot)
  const state=p.decision.status,flag=p.declines?.length?'　·　疑似退化':''
  const verdictText=statusText[state]+(state==='pass'&&!flag?' · 本次未见明显异常':'')+flag
  const heading='<div class="resultTop"><div class="big">'+(p.score==null||!p.complete&&p.scored===0?'—':p.score)+'<small> / 100</small></div><div class="resultInfo"><strong>'+label+'</strong><div>'+esc(name)+'</div></div><span class="stamp">'+verdictText+'</span></div>'
  const coverage='<div class="coverage">'+(p.complete?'已评 ':'评分覆盖 ')+p.scored+' / '+p.planned+' 项'+(b.judge_name?'　·　评委 '+esc(b.judge_name):'')+(p.format_total?'　·　格式合格 '+p.format_ok+'/'+p.format_total:'')+'</div>'
  const why=p.planned===1&&single?.assessment&&(single.review||!p.scored)&&!b.running?'<p class="verdict">'+esc(single.assessment.note)+'</p>':''
  const base=prev?'<div class="baseline">与 '+date(prev.when)+' 的 '+prev.pairs+' 项同题比较　'+prev.right+' → '+prev.left+' 分（'+(prev.delta>0?'+':'')+prev.delta+'）</div>':''
  const warnings=p.signals.length?'<div class="cautions">'+p.signals.map(esc).join(' ')+'</div>':''
  return '<div class="result '+state+(p.declines?.length?' decline':'')+'">'+heading+coverage+(values&&p.planned>1?'<div class="breakdown">'+values+'</div>':'')+outcome(p,b)+why+base+warnings+'</div>'
 }).join('')
 let comp=''
 if(rows.length===2&&!rows.some(x=>x.b.running)){
   const m=other?commonScore(rows):batch.comparison
   const full=m&&rows.every(x=>x.b.report[x.slot].planned===m.pairs)
   comp='<p class="compare">'+(m?(full?'全部可比':'仅部分可比')+'　'+m.pairs+' 项同题、同档、同评分方式，按上方顺序得分为 <b>'+m.left+' / '+m.right+'</b>。':'没有可直接配对的成绩。请使用相同题面、轮次、推理档位和评委。')+'</p>'
 }
 if(rows.length>2)comp='<p class="compare">分别展示各组成绩。选择两款模型可核对同题得分。</p>'
 return '<div class="results">'+panels+'</div>'+comp
}
function reviewDetails(r){
 if(blind)return ''
 const v=r.review,a=r.technical
 if(!v&&!a)return ''
 const checks=items=>(items||[]).map(t=>'<div class="'+(t.ok?'goodtext':'badtext')+'">'+(t.ok?'✓ ':'× ')+esc(t.name)+'</div>').join('')
 let content=''
 if(v?.status==='ok'){
   content+='<p class="caption">评委　'+esc(v.judge)+'　·　'+v.frames+' 帧</p>'
   content+=v.dimensions.map(d=>'<div class="metric"><span>'+esc(d.name)+'</span><meter min="0" max="10" value="'+d.score+'"></meter><b>'+d.score+'/10</b><small>权重 '+d.weight+'%</small></div>').join('')
   content+='<p class="verdict">'+esc(v.comment)+'</p>'+checks(v.checks)
   if(v.checks.some(t=>!t.ok))content+='<p class="caption">缺失关键特征时会限制最高分，具体规则见「怎么测」。</p>'
 }else if(v?.error)content+='<p class="badtext">'+esc(v.error)+'</p>'
 if(r.previous_review)content+='<div class="check muted">'+esc(date(r.previous_review.date)+'　'+r.previous_review.judge+'　'+r.previous_review.error)+' 本次异常未计分。</div>'
 if(a)content+='<div class="check"><b>本地技术检查</b>　'+esc(a.reason)+checks(a.checks)+'</div>'
 return '<details class="review"><summary>'+(v?.status==='ok'?'本轮视觉评分　'+v.score+' / 100':'本轮技术检查与评审状态')+'</summary>'+content+'</details>'
}
function summary(rows){
 if(blind||!['logic','rules','context','ability','candy'].includes(kind)||!rows.length)return ''
 const body=rows.map((x,i)=>{
   const arr=x.b.records.filter(r=>r.kind===kind&&r.slot===x.slot),ok=arr.filter(r=>r.grade&&r.status==='ok')
   const score=ok.reduce((s,r)=>s+r.grade.passed,0),n=ok.reduce((s,r)=>s+r.grade.total,0)
   return '<tr><td>'+esc(displayName(x,i))+'</td><td>'+ok.length+' / '+x.b.rounds+'</td><td>'+(n?score+' / '+n:'—')+'</td><td>'+(n?ok.filter(a=>a.grade.format_ok).length+' / '+ok.length:'—')+'</td><td>'+arr.filter(a=>a.status!=='ok').length+'</td></tr>'
 }).join('')
 let comment=''
 if(rows.length===2){
   const answers=x=>x.b.records.filter(r=>r.kind===kind&&r.slot===x.slot&&r.status==='ok'&&r.grade)
   const [a,b]=rows.map(answers)
   const pairs=a.map(r=>[r,b.find(t=>t.prompt===r.prompt&&t.round===r.round&&t.grade.total===r.grade.total&&r.effort===t.effort&&r.assessment.method===t.assessment.method)]).filter(p=>p[1])
   if(pairs.length){
     const diffs=pairs.map(([u,v])=>u.grade.passed-v.grade.passed)
     const lead=diffs.filter(x=>x>0).length,even=diffs.filter(x=>x===0).length,behind=diffs.length-lead-even
     const line=blind?'样本 A 对样本 B':'表中第一项对第二项'
     comment='<p class="caption">'+line+'，按同题同档的内容得分比较，'+lead+' 轮更高、'+even+' 轮持平、'+behind+' 轮更低。'
     if(pairs.length<3)comment+='可配对轮次不足 3 轮，建议复测。'
     else if(lead===pairs.length||behind===pairs.length)comment+='差异方向一致，建议换时段再测，并核对实际档位与版本。'
     else comment+='本项没有出现连续三轮同一方得分更低的情况。'
     comment+='</p>'
   }
 }
 return '<div class="tablebox"><table><thead><tr><th>各轮汇总</th><th>已判分轮次</th><th>内容命中</th><th>格式合格</th><th>异常</th></tr></thead><tbody>'+body+'</tbody></table></div>'+comment
}
function card(x,i){
 let r=x.r, b=x.b
 let name=displayName(x,i)
 const line=tags=>'<div class="tags">'+tags.filter(Boolean).map(s=>'<span>'+esc(s)+'</span>').join('')+'</div>'
 let tags=blind?['第 '+round+' 轮']:[other?date(b.created):'',labels[b.effort]+'档',r?.seconds!=null?Number(r.seconds).toFixed(1)+' 秒':'',r?.output_tokens!=null?'输出 '+r.output_tokens.toLocaleString()+' token':'']
 if(b.effort==='default'&&!blind)tags[1]='跟随模型'
 const top='<article class="card" data-card="'+i+'"><div class="cardhead"><h3>'+esc(name)+'</h3>'+line(tags)+'</div>'
 if(!r)return top+'<div class="cardfoot muted">'+(b.running?'生成后将在这里显示。':'本轮未执行。')+'</div></article>'
 let html=top
 if(r.image)html+='<button class="preview" data-action="large" aria-label="放大预览"><img src="'+imageURL(r)+'" alt="骑车鹈鹕预览"></button>'
 html+='<div class="cardfoot">'
 if(r.status!=='ok'){
   html+='<p class="badtext">'+esc({truncated:'作答被截断',error:'调用异常',cancelled:'已停止'}[r.status]||'未完成')+'</p><p class="caption">'+esc(r.error||'该回答不计入内容分。')+'</p>'
 }else if(r.grade&&!blind){
   let g=r.grade
   html+='<div class="row"><div class="score">'+g.passed+' / '+g.total+'</div><span class="'+(g.format_ok?'chip':'badtext')+'">格式'+(g.format_ok?'合格':'未通过')+'</span></div><p class="caption">本轮内容命中项</p>'
   if(g.levels)html+='<div class="breakdown">'+g.levels.map(l=>'<span>'+esc(l.name)+' '+l.passed+'/'+l.total+'</span>').join('')+'</div>'
   html+='<details><summary>逐题核对</summary>'+g.checks.map(t=>'<div class="check"><strong class="'+(t.ok?'goodtext':'badtext')+'">'+(t.ok?'✓ ':'× ')+esc(t.name)+'</strong><div>参考值　'+esc(t.expected)+'</div>'+(!t.ok?'<div>回答值　'+esc(t.actual)+'</div>':'')+'</div>').join('')+'</details><br>'
 }else if(blind&&r.grade)html+='<p>揭晓后显示自动得分。</p>'
 else if(r.preview_error||r.grading_error)html+='<p class="notice">'+esc(r.preview_error||r.grading_error)+'</p>'
 else if(r.image){
   const motion=r.kind!=='still'
   html+='<p class="caption">'+(motion?(r.visual.motion?'<span class="goodtext">画面有变化</span>　'+(r.visual.clip_ms/1000).toFixed(1)+' 秒循环预览':'<span class="badtext">采样期间画面未变</span>'):'静态原题 · 画面不会动')+'　点击画面可放大。</p>'
 }else html+='<p class="caption">正在处理本机预览或评分…</p>'
 html+='<div class="row"><div class="actions"><button data-action="source">原始回答</button>'+(!blind?'<button data-action="meta">调用详情</button>':'')+'</div>'+(r.image?'<button data-action="download" class="link">保存预览 ↓</button>':'')+'</div>'
 html+=reviewDetails(r)
 return html+'</div></article>'
}
function draw(){
 if(!batch)return
 const available=batch.kinds.filter(k=>!other||other.kinds.includes(k))
 if(!available.includes(kind))kind=available[0]
 if(!kind)return
 const rows=entries(),rounds=other?Math.min(batch.rounds,other.rounds):batch.rounds
 $('eyebrow').textContent=(other?'跨记录对照':batch.demo?'离线演示 · 预设成绩':batch.origin==='历史样本'?'历史样本':'本机记录')+'　/　'+date(batch.created)+(batch.seed&&batch.kinds.some(k=>['ability','scene'].includes(k))?'　/　种子 '+batch.seed:'')
 $('title').textContent=(available.length>1?'测评结果':info.kinds[kind])+(other?' · 历史对照':rows.length>1?' · 并排对照':'')
 $('pair').textContent=other?'移除对照':'对比历史'
 $('pair').disabled=!!batch.running
 $('export').disabled=blind
 $('refresh').disabled=running
 $('reuse').disabled=running||blind||!!other||!info.live||batch.names.length>2
 const alerts=[]
 if(batch.interrupted)alerts.push('本组提前结束。已完成的回答仍可查看。')
 if(batch.running)alerts.push('进行中，已收到 '+batch.records.length+' / '+batch.planned+' 份回答。离开标签页后任务会继续。')
 if(other&&other.effort!==batch.effort)alerts.push('两组请求档位不同，请避免直接比较。')
 if(new Set(rows.map(x=>x.r?.signature).filter(Boolean)).size>1)alerts.push('题目内容不同，建议按相同题目重新比较。')
 if(new Set(rows.map(x=>x.name.split(' · ')[0])).size>1)alerts.push('这些是不同型号的横向对比，不能据此判断同一型号是否退步。')
 $('status').innerHTML=alerts.length?'<div class="notice">'+alerts.map(esc).join('<br>')+'</div>':''
 $('tabs').innerHTML=available.length>1?available.map(k=>'<button data-kind="'+k+'" class="'+(k===kind?'on':'')+'">'+info.kinds[k]+'</button>').join(''):''
 $('tools').innerHTML='<div class="seg">'+(rounds>1?Array.from({length:rounds},(_,i)=>'<button data-round="'+(i+1)+'" class="'+(i+1===round?'on':'')+'">第 '+(i+1)+' 轮</button>').join(''):'<span class="muted">'+(kind==='motion'?'HTML + SVG 动画':notes[kind])+'</span>')+'</div><div class="actions">'+(rows.length>1?'<button id="blind">'+(blind?'揭晓模型':'隐藏名称盲比')+'</button>':'')+'<button class="link" id="question">查看原题 ↗</button></div>'
 $('question').onclick=()=>code(info.kinds[kind]+' · 本轮题目',rows.find(x=>x.r)?.r.prompt||info.tasks[kind][round-1].prompt)
 if($('blind'))$('blind').onclick=()=>{
    blind=!blind
    if(blind){
     order=rows.map((_,i)=>i)
     for(let i=order.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[order[i],order[j]]=[order[j],order[i]]}
    }
    if(!blind){const map=rows.map((x,i)=>String.fromCharCode(65+i)+' = '+x.name).join('，');toast(map)}
    draw()
 }
 $('scoreboard').innerHTML=scoreboard(rows)
 $('summary').innerHTML=summary(rows)
 $('display').innerHTML='<div class="cards" data-count="'+rows.length+'" style="--n:'+(rows.length>3?2:rows.length)+'">'+rows.map(card).join('')+'</div>'
 $('description').innerHTML=kind==='motion'?'<p>动画为离线录制的循环片段，点击可放大。<a href="https://linux.do/t/topic/2702004" target="_blank" rel="noreferrer">社区原题 ↗</a></p>':kind==='scene'?'<p>随机场景与校验码由种子生成。画面变化先在本地检查，骑行动作和构图交给评委判断。</p>':kind==='still'?'<p>静态原题只要求绘制一张 SVG。<a href="https://simonwillison.net/2024/Oct/25/pelicans-on-a-bicycle/" target="_blank" rel="noreferrer">Simon Willison 原题 ↗</a></p>':'<p>内容按正确项占比计分，格式单列。每类先取多轮均值，再对已评题型等权平均。单次分数无法判断模型是否退步。</p>'
}
$('tabs').onclick=e=>{if(e.target.dataset.kind){kind=e.target.dataset.kind;draw()}}
$('tools').onclick=e=>{if(e.target.dataset.round){round=Number(e.target.dataset.round);draw()}}
$('display').onclick=e=>{
 const op=e.target.closest('[data-action]')?.dataset.action
 if(!op)return
 const index=Number(e.target.closest('[data-card]').dataset.card)
 const x=entries()[index],r=x.r
 if(op==='large')modal(displayName(x,index),'<img src="'+imageURL(r)+'" alt="鹈鹕作答放大图">',true)
 if(op==='source')code('模型原始回答',r.text||'没有返回文本。',r.id+'.txt')
 if(op==='download'){
   const a=document.createElement('a');a.href=imageURL(r);a.download=r.image;a.click()
 }
 if(op==='meta'){
  const vals=[['所选模型',x.name],['请求档位',r.effort],['接口回显',r.returned||'未提供'],['开始时间',date(r.started)],['状态',r.http?String(r.http)+' / '+(r.stop||r.status):r.status],['用时',r.seconds+' 秒'],['输入 token',r.input_tokens??'未提供'],['输出 token',r.output_tokens??'未提供'],['推理 token',r.reasoning_tokens??'未提供'],['输出上限',r.limit],['题目摘要值',r.signature]]
  modal('调用详情','<div class="tablebox"><table>'+vals.map(([a,b])=>'<tr><th>'+a+'</th><td>'+esc(b)+'</td></tr>').join('')+'</table></div><p>每道测试独立执行，无工具、无历史对话。返回的名称、耗时和用量都不能单独证实底层模型身份。</p>')
 }
}
$('feedback').onclick=()=>modal('问题与建议',`
<p>先<a href="https://github.com/ppz102524/PelicanBench/issues" target="_blank" rel="noopener noreferrer">查看已有反馈 ↗</a>。如果有人提过，可以直接在原帖补充。</p>
<div class="feedback-links">
 <a href="https://github.com/ppz102524/PelicanBench/issues/new?template=bug_report.md" target="_blank" rel="noopener noreferrer"><strong>报告问题 ↗</strong><span>安装失败、动画不动、判分异常或接口报错</span></a>
 <a href="https://github.com/ppz102524/PelicanBench/issues/new?template=feature_request.md" target="_blank" rel="noopener noreferrer"><strong>提出建议 ↗</strong><span>新题目、评分规则、界面改进或其他体验反馈</span></a>
</div>
<p>链接会在新标签页打开 GitHub。登录并提交后，项目维护者就能看到你的反馈。工具不会自动附带本机数据。</p>
<div class="feedback-note"><strong>反馈内容公开可见。</strong>请遮住截图中的敏感信息，勿粘贴 API 密钥、私人地址、配置文件、完整记录或安全漏洞细节。</div>`)
$('guide').onclick=()=>modal('怎么测、怎么看成绩',`
<h3>先跑一轮快速测评</h3><p>动态鹈鹕加糖果推理，每个模型需要 2 次作答和最多 1 次看图。离线演示使用预制动画和固定答案，不调用任何接口。接入真实模型请在项目目录运行 python start.py --configure，支持 Magpie、OpenAI 兼容 Chat Completions 和 Anthropic Messages。自定义渠道的模型列表从本机配置读取，修改后需重启。</p>
<h3>怎样算通过</h3><p>每个项目、每轮都要达标。默认绘图至少 75 分且所有关键特征通过，糖果题要答最少 21 颗，其他客观题至少 80 分。任一失败会单列。缺少评委、网络故障或不完整的预览会标明证据不足。通过线可在左侧调整，历史记录保留当时设置。</p>
<p>同一题型至少有 3 轮可比成绩，均分下滑至少 15 分，且至少三分之二轮次下降达到同一幅度时，才提示疑似退化。固定题对照历史均分，变式题对照同题轮次。这套经验规则仅作筛查，不能确认模型身份。</p>
<h3>新模型怎样同步</h3><p>在 Magpie 添加、启用并让当前密钥可见，点「刷新模型」。实时列表来自本机 /v1/models。离线时只能浏览旧配置和记录。上游暂停或限额时，列表内的模型仍可能调用失败。</p>
<h3>分数怎样计算</h3><p>客观题按答对项占比换算百分制，格式另列。每个题型先取多轮均值，再对已评分的题型等权平均。固定糖果题只判一个答案，建议结合多轮变式看。缺失评审、截断、接口异常和停止的项目不算零分，缺项时只显示已评均分和覆盖数。</p>
<p>参考 <a href="https://manxue.facingagi.com/" target="_blank" rel="noreferrer">鹈鹕观察站</a> 加入随机场景、校验码和多帧核验。参考 <a href="https://tihu.app/rules/" target="_blank" rel="noreferrer">Tihu 规则</a>，鹈鹕、自行车、姿态、构图、完整性分别占 25%、25%、20%、15%、15%。每项 1–10 分，按权重折算到 100 分。长嘴或双轮不清时上限 59，姿态或运动不符上限 69，场景不符上限 79，画面校验码不符上限 89。</p>
<p>静图只取 1 帧，动画取 6 帧。仅发送作品画面和评分要求给所选的单个评委，尽量选不同厂商。画面内的文字也会被看到。技术检查只检测原文和像素变化等条件。依赖外部资源、手动启动或延时的作品可能无法预览。离线录制的循环片段不能操作。</p>
<h3>怎么跟上次比较</h3><p>借鉴 <a href="https://github.com/HoneyMeta/ccfingerprint" target="_blank" rel="noreferrer">CCFingerprint</a> 的可复现测试思路。点「按原条件复测」可填回当前记录的设置，不会自动发送。重测同一型号时保持种子、题型、轮次、请求档位和评委相同，建议复测 3 轮。工具会找同名模型最近可配对的历史成绩。持续降低时再换时段复测，核对用量、版本及路由。单次得分和接口回显无法确认模型身份或是否降智。</p>
<p>本地自编题及单评委分数不能与网站榜单换算。不会向参考网站提交密钥或记录。测试经配置的接口发送到所选渠道，本机 records 保存原始作答和评审，导出文件含原文。停止后已发出的请求可能计费。</p>`)
function updateState(s){
 lastStatus=s;running=s.busy;$('refresh').disabled=running
 $('reuse').disabled=running||blind||!!other||!info.live||!batch||batch.names.length>2;$('controls').disabled=running;$('go').hidden=running;$('busy').hidden=!running
 $('meter').max=s.total||1;$('meter').value=s.done
 if(running){
   $('wait').textContent=s.stage+'　·　已完成 '+s.done+'/'+s.total+'　·　'+Math.max(0,Math.floor(Date.now()/1000-s.started))+' 秒'+(s.chars?'　·　已收到 '+s.chars.toLocaleString()+' 字符':'')
 }else{$('stop').disabled=false;$('stop').textContent='停止后续请求'}
 if(s.error&&s.error!==lastError){lastError=s.error;toast(s.error)}
 update()
}
async function poll(){
 if(!info||loading)return
 loading=true
 try{
  const s=await api('state'),was=running
  updateState(s)
  if(version!==s.version||was!==running){
    version=s.version
    info.history=await api('history');$('num').textContent=info.history.length
    if(following===s.id&&s.id){
      let b=await api('load',{id:s.id})
      if(!batch||batch.id!==s.id)return
      batch=b
      const last=b.records.at(-1)
      if(last&&running){kind=last.kind;round=last.round}
      if(!s.busy){kind=b.kinds[0];round=1}
      draw()
      if(!s.busy){following='';toast(s.error||'本组已保存到测试记录。')}
    }
  }
 }catch(e){$('net').textContent='连接已断开';$('net').classList.remove('good');$('go').disabled=true;clearInterval(timer);toast('请重新双击启动文件。')}
 finally{loading=false}
}
function welcome(){
 const demo=info.source==='demo'
 $('scoreboard').innerHTML='<div class="welcome"><div><div class="eyebrow">PELICAN BENCH　/　'+(demo?'离线体验':'快速测评')+'</div><h2>一段骑行动画，一道糖果题。</h2><p>动画评分至少 '+info.policy.visual+' 分且通过动作核验，糖果题答对最少 21 颗。每项都达标才通过。</p><p>'+(demo?'左侧选「青湾」查看通过示例，选「浅滩」查看单项失败。示例使用合成动画和预设分数，不会调用模型。':'选好模型，检查评委与调用次数，然后开始测试。')+'</p><button class="primary" id="begin">查看测试设置</button></div><img src="/demo.webp" alt="离线鹈鹕演示动画"></div>'
 $('begin').onclick=()=>{$('one').focus();document.querySelector('aside').scrollIntoView({behavior:'smooth'})}
}
async function init(){
 info=await api('info');setPolicy(info.policy);$('effort').value=info.effort;tasks();fillModels();updateState(info.state);version=info.state.version;$('num').textContent=info.history.length
 if(info.state.busy)following=info.state.id
 const selected=following||info.history.find(x=>x.origin!=='历史样本')?.id||info.history.find(x=>x.kinds.includes('motion'))?.id||info.history[0]?.id
 if(selected)await show(selected)
 else{welcome();$('title').textContent=isDemo()?'试一试自动评分':'开始第一次测试';$('eyebrow').textContent='暂无记录';$('pair').disabled=$('export').disabled=true}
}
let timer=setInterval(poll,2200)
init()
