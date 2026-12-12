const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let env, runs = [], detail, pending = false, version = 0;
let deleting = null, savingCase = false;
const selected = new Set();
const available = () => Object.keys(env.cases).filter(k => !env.unavailable?.[k]);
const page = () => location.hash.slice(1) || "cases";
const busy = () => runs.some(r => ["执行中","等待执行"].includes(r.status));
const pill = (s) => `<span class="pill ${s==="已完成"?"ok":s==="未执行"?"warn":/失败|异常|中断/.test(s)?"bad":""}">${esc(s)}</span>`;
const kind = r => r.kind === "self" ? "评分规则自检" : "Brainary 场景测试";
const testLabel = name => name.replace(/\\u([0-9a-f]{4})/gi, (_, digits) =>
  String.fromCharCode(parseInt(digits,16)));
const date = id => id.slice(0,10)+" "+id.slice(11,19).replaceAll("-",":");
async function api(path, opts){
  const res = await fetch(path, opts);
  const value = await res.json();
  if(!res.ok) throw Error(value.error || `请求失败 ${res.status}`);
  return value;
}
function title(text, sub=""){
  return `<div class="title"><div><h1>${text}</h1>${sub?`<p>${sub}</p>`:""}</div></div>`;
}
function entry(r){
  return `<a class="entry" href="#run/${r.id}"><span><b>${kind(r)}</b><small>${date(r.id)}</small></span>${pill(r.status)}</a>`;
}
function control(){
  return `<section class="panel"><h2>执行配置</h2>
  <div class="row"><span>测试对象</span><b>Brainary</b></div>
  <div class="row"><span>执行方式</span><b>TypeScript SDK · v0.3</b></div>
  <div class="row"><span>已选场景</span><b>${selected.size} / ${available().length}</b></div>
  ${env.issues.length?`<div class="callout">环境有 ${env.issues.length} 项待处理。<a href="#environment">查看详情</a></div>`:""}
  <button class="primary" data-start="live" ${!selected.size||pending||busy()?"disabled":""}>${busy()?"任务执行中":"运行所选测试"}</button></section>
  <section class="panel"><h3>评分规则自检</h3><p class="fine">用固定回答验证新值、旧值和未知回答的判分逻辑。</p>
  <button data-start="self" ${pending||busy()?"disabled":""}>运行自检</button></section>`;
}
function workbench(){
  return title("用例工作台","选择测试场景，执行后可查看每轮调用和判分证据。")+
  `<div class="metrics">${[["可用场景",available().length,"项"],["历史运行",runs.length,"次"],["执行中",runs.filter(r=>["执行中","等待执行"].includes(r.status)).length,"项"]].map(([n,v,u])=>`<div class="metric"><span>${n}</span><strong>${v}</strong> <small>${u}</small></div>`).join("")}</div>
  <div class="grid"><div class="stack"><section class="panel"><div class="bar case-toolbar"><h2>工作记忆用例</h2><div class="actions"><button class="link" id="toggle">${selected.size===available().length&&selected.size?"清空选择":"全部选择"}</button><button id="add-case">添加用例</button></div></div>
  <div class="choices">${Object.entries(env.cases).map(([id,[name,goal]])=>`<div class="case-row"><label class="choice ${env.unavailable?.[id]?"unavailable":""}"><input type="checkbox" value="${id}" ${selected.has(id)?"checked":""} ${env.unavailable?.[id]?"disabled":""}><span><strong>${esc(name)}${env.unavailable?.[id]?" · 暂不可用":""}</strong><small>${esc(goal)}</small></span></label><button class="link danger" data-delete="${esc(id)}" aria-label="删除用例：${esc(name)}">删除</button></div>`).join("")||'<p class="empty-state">还没有用例，点击“添加用例”开始，或恢复下方已删除的用例。</p>'}</div>
  ${Object.keys(env.deleted||{}).length?`<details class="deleted-cases"><summary>已删除用例（${Object.keys(env.deleted).length}）</summary>${Object.entries(env.deleted).map(([id,name])=>`<div class="row"><span>${esc(name)}</span><button data-restore="${esc(id)}" aria-label="恢复用例：${esc(name)}">恢复</button></div>`).join("")}</details>`:""}</section>
  <section class="panel"><div class="bar"><h2>最近运行</h2><a href="#runs">查看全部</a></div><div class="history">${runs.slice(0,2).map(entry).join("")||"暂无记录"}</div></section></div>
  <div class="stack" id="control">${control()}</div></div>`;
}
function environment(){
  return title("运行环境")+`<section class="panel"><div class="bar"><h2>本机配置</h2><button id="refresh">重新检查</button></div>
  ${env.issues.map(i=>`<div class="callout">${esc(i)}</div>`).join("")||pill("环境预检就绪")}
  ${Object.entries(env.info).map(([k,v])=>`<div class="row"><b>${esc(k)}</b><code>${esc(v)}</code></div>`).join("")}
  <p class="fine">SDK 已切换至 TypeScript。依赖安装与构建见本地 README；模型会话测试使用启动平台时的模型认证环境。工作记忆读写测试不调用模型。</p>
  <a href="${esc(env.doc)}" target="_blank" rel="noreferrer">会话 API 文档</a></section>`;
}
function recordPanel(name,r){
  if(!r) return `<section class="panel"><div class="bar"><h3>${esc(name)}</h3>${pill("待执行")}</div></section>`;
  const err=Array.isArray(r.error)?r.error.join("；"):r.error;
  return `<section class="panel"><div class="bar"><h3>${esc(name)}</h3>${pill(r.status)}</div>
    ${err?`<p class="callout">${esc(err)}</p>`:""}
    ${(r.checks||[]).map(c=>`<div class="row"><span>${esc(c.name)}</span>${pill(c.passed?"断言通过":"断言失败")}</div>`).join("")}
    ${Object.entries(r.answers||{}).map(([k,a])=>`<p>${esc(k)} · <b>${esc(a.score)}</b> · ${esc(a.seconds)} 秒</p>`).join("")}
    ${"comparable" in r?`<p>压缩配对比较：${r.comparable?"纳入":"未纳入"}</p>`:""}
    ${r.calls?.length?`<details><summary>调用证据（${r.calls.length}）</summary><pre>${esc(JSON.stringify(r.calls,null,2))}</pre></details>`:""}</section>`;
}
function runDetail(r){
  const base="/api/runs/"+r.id+"/";
  return title(kind(r), date(r.id))+
  `<div class="stack"><section class="panel"><div class="bar"><h2>运行结果</h2>${pill(r.status)}</div>
  ${r.kind==="live"?`<p>已记录终态 ${r.done} / ${r.cases.length} 个场景</p>`:"<p>本次只检验评分函数，未调用模型。</p>"}
  ${r.error?`<p>${esc(r.error)}</p>`:""}<div class="actions">
  ${r.report?`<a class="btn" href="${base}report.html" target="_blank" rel="noopener">打开 HTML 报告</a>`:""}
  ${r.exit_code!==undefined?`<a class="btn" href="${base}pytest.log" target="_blank" rel="noopener">执行日志</a>`:""}
  <a class="btn" href="#runs">返回运行记录</a></div></section>
  ${r.kind==="self"?(r.outcomes||[]).map(o=>`<div class="panel bar"><code>${esc(testLabel(o.name))}</code>${pill(({passed:"已通过",failure:"测试失败",error:"运行异常",skipped:"未执行"})[o.result])}</div>`).join(""):
  (r.records.smoke?recordPanel("真实调用预检",r.records.smoke):"")+r.cases.map(k=>recordPanel(r.case_labels?.[k]?.[0]||r.records[k]?.definition?.name||env.cases[k]?.[0]||k,r.records[k])).join("")}</div>`;
}
function render(){
  const p=page(), key=p.startsWith("run/")?"runs":p;
  document.querySelectorAll("nav a").forEach(a=>a.toggleAttribute("aria-current",a.hash==="#"+key));
  $("crumb").textContent=({cases:"用例工作台",runs:"运行记录",environment:"运行环境"})[key]||"工作区";
  if(p==="environment") $("content").innerHTML=environment();
  else if(p==="runs") $("content").innerHTML=title("运行记录")+`<div class="history">${runs.map(entry).join("")||"暂无记录"}</div>`;
  else if(p.startsWith("run/")) $("content").innerHTML=detail?.id===p.slice(4)?runDetail(detail):title("读取运行详情…");
  else $("content").innerHTML=workbench();
}
async function refresh(check=false){
  const epoch=++version, p=page();
  try{
    const [nextEnv,list,row]=await Promise.all([check||!env?api("/api/bootstrap"):env,api("/api/runs"),p.startsWith("run/")?api("/api/runs/"+encodeURIComponent(p.slice(4))):null]);
    if(epoch!==version||p!==page()) return;
    if(!env) Object.keys(nextEnv.cases).filter(k=>!nextEnv.unavailable?.[k]).forEach(k=>selected.add(k));
    for(const key of selected) if(!nextEnv.cases[key]||nextEnv.unavailable?.[key])selected.delete(key);
    env=nextEnv;runs=list;detail=row;render();$("notice").textContent="";
  }catch(e){if(epoch===version)$("notice").textContent=e.message;}
}
document.addEventListener("change",e=>{
  if(!e.target.matches(".choice input"))return;
  const {checked,value}=e.target;
  if(checked)selected.add(value);else selected.delete(value);
  $("control").innerHTML=control();
  $("toggle").textContent=selected.size===available().length?"清空选择":"全部选择";
});
document.addEventListener("click",async e=>{
  const el=e.target.closest("button");if(!el)return;
  if(el.dataset.close){$(el.dataset.close).close();return;}
  if(el.id==="add-case"){
    $("case-form").reset();$("case-error").hidden=true;updateCaseType();$("case-dialog").showModal();$("case-name").focus();return;
  }
  if(el.dataset.delete){
    deleting=el.dataset.delete;$("delete-name").textContent=`确定删除“${env.cases[deleting][0]}”？`;
    $("delete-error").hidden=true;$("delete-dialog").showModal();return;
  }
  if(el.id==="confirm-delete"){
    if(!deleting||savingCase)return;
    savingCase=true;el.disabled=true;
    try{await mutateCase(`/api/cases/${encodeURIComponent(deleting)}`,"DELETE");selected.delete(deleting);$("delete-dialog").close();await refresh(true);$("notice").textContent="用例已删除，可在“已删除用例”中恢复。";$("add-case")?.focus();}
    catch(error){formError("delete-error",error.message);}
    finally{savingCase=false;el.disabled=false;}
    return;
  }
  if(el.dataset.restore){
    if(savingCase)return;savingCase=true;el.disabled=true;
    try{await mutateCase(`/api/cases/${encodeURIComponent(el.dataset.restore)}/restore`,"POST",{});await refresh(true);$("notice").textContent="用例已恢复。";}
    catch(error){$("notice").textContent=error.message;el.disabled=false;}
    finally{savingCase=false;}
    return;
  }
  if(el.id==="toggle"){if(selected.size===available().length)selected.clear();else available().forEach(k=>selected.add(k));render();return;}
  if(el.id==="refresh"){await refresh(true);return;}
  if(!el.dataset.start||pending)return;
  pending=true;render();
  try{const result=await api("/api/runs",{method:"POST",headers:{"Content-Type":"application/json","X-Run-Token":env.token},body:JSON.stringify({kind:el.dataset.start,cases:[...selected]})});location.hash="run/"+result.id;}
  catch(error){$("notice").textContent=error.message;render();}
  finally{pending=false;if(page()==="cases")render();}
});
function mutateCase(path,method,data){
  return api(path,{method,headers:{"Content-Type":"application/json","X-Run-Token":env.token},...(data===undefined?{}:{body:JSON.stringify(data)})});
}
function formError(id,message){const box=$(id);box.textContent=message;box.hidden=false;box.focus();}
function updateCaseType(){
  const conversation=$("case-type").value==="conversation";
  $("conversation-fields").disabled=!conversation;$("conversation-fields").hidden=!conversation;
  $("memory-fields").disabled=conversation;$("memory-fields").hidden=conversation;
  $("memory-help").textContent=$("case-type").value==="memory_snapshot"?"执行写入和更新后，读取旧快照，确认旧值保留且当前值不变，最后删除数据。":"按固定流程注册数据结构、写入初始值、更新、读取并删除。";
}
$("case-type").addEventListener("change",updateCaseType);
$("case-form").addEventListener("submit",async e=>{
  e.preventDefault();if(savingCase)return;
  const data=Object.fromEntries(new FormData(e.target));
  if(data.scenario==="conversation")data.turns=data.turns.split(/\r?\n/).map(t=>t.trim()).filter(Boolean);
  savingCase=true;$("case-save").disabled=true;$("case-save").textContent="保存中…";$("case-error").hidden=true;
  try{const result=await mutateCase("/api/cases","POST",data);selected.add(result.id);$("case-dialog").close();await refresh(true);$("notice").textContent=`已添加“${data.name}”，现在可以勾选运行。`;$("add-case")?.focus();}
  catch(error){formError("case-error",error.message);}
  finally{savingCase=false;$("case-save").disabled=false;$("case-save").textContent="保存用例";}
});
window.addEventListener("hashchange",()=>refresh());
setInterval(()=>{if(!document.hidden&&!savingCase&&busy())refresh();},1200);
refresh(true);
