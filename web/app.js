const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const api = async (path, options = {}) => {
  const response = await fetch(path, {headers: {"Content-Type":"application/json"}, ...options});
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail?.message || payload.detail || `Request failed (${response.status})`);
  return payload;
};
const state = {page:"overview", mode:"fixture", orders:[], tools:[], graph:null, selectedNode:null, graphFocus:null, graphPan:{x:0,y:0}, graphScale:1, graphPointer:null, agentStatus:null};
const nodeColors = {Agent:"#bda0ff",TaskType:"#86c9ff",Skill:"#8abaff",Tool:"#70d6a4",MCPServer:"#f6c96d",Entity:"#c5a675"};
const taskBySkill = {order_support:"What is the status of this order?",product_research:"Which product categories were purchased in this order?",billing_review:"Compare payment methods and installment amounts for this order.",delivery_investigation:"Was this order delivered late? Compare the promised and actual dates.",customer_context:"Which other orders did this customer place?",refund_review:"Check refund eligibility for this order using the demo policy."};

function navigate(page) {
  if (!$("#page-"+page)) return;
  state.page=page;
  document.body.classList.toggle("workspace-view", page !== "overview");
  document.body.classList.remove("site-nav-open");
  $("#publicMenuToggle").setAttribute("aria-expanded","false");
  $$(".page").forEach(el=>el.classList.toggle("active",el.id===`page-${page}`));
  $$(".nav-item").forEach(el=>el.classList.toggle("active",el.dataset.page===page));
  const label={overview:"Overview",playground:"Playground",graph:"Graph Explorer",learning:"Learning Lab",registry:"Tool Registry",evaluations:"Evaluations",docs:"Documentation"}[page];
  $("#pageCrumb").textContent=label;
  document.body.classList.remove("nav-open");
  if(page==="graph"&&!state.graph) loadGraph();
  if(page==="registry"&&!state.tools.length) loadRegistry();
  if(page==="playground"&&!state.demoCatalogs) loadDemoCatalogs();
}
$$('[data-page]').forEach(el=>el.addEventListener("click",e=>{e.preventDefault();navigate(el.dataset.page)}));
$$('[data-go]').forEach(el=>el.addEventListener("click",()=>navigate(el.dataset.go)));
$("#mobileMenu").addEventListener("click",()=>document.body.classList.toggle("nav-open"));
$("#publicMenuToggle").addEventListener("click",e=>{const open=document.body.classList.toggle("site-nav-open");e.currentTarget.setAttribute("aria-expanded",String(open))});
$("#publicNavLinks").addEventListener("click",e=>{if(e.target.closest("a")){document.body.classList.remove("site-nav-open");$("#publicMenuToggle").setAttribute("aria-expanded","false")}});
$("#themeToggle").addEventListener("click",()=>document.body.classList.toggle("night"));

const explainerBeats=[
  {title:"A growing catalog",text:"An agent may have many connected tools. Sending every definition can add irrelevant context before the task begins.",step:"01 — CATALOG"},
  {title:"A task arrives",text:"The host sends a plain-language request and the catalog boundary to ContextGraph.",step:"02 — TASK"},
  {title:"Relevant capabilities surface",text:"Retrieval selects a focused tool set and explains why each definition was included.",step:"03 — RETRIEVE"},
  {title:"Declared prerequisites follow",text:"The graph adds get_order because the selected refund eligibility tool declares that prerequisite.",step:"04 — RESOLVE"},
  {title:"The agent host stays in control",text:"The SDK returns tool metadata. The host executes it. The same integration pattern can serve retail, support, developer, and finance workflows.",step:"05 — INTEGRATE"},
];
let explainerTimer=null;
function showExplainerStep(index){
  const stage=$("#explainerStage"),step=(index+explainerBeats.length)%explainerBeats.length,beat=explainerBeats[step];
  stage.dataset.step=String(step);$("#explainerCounter").textContent=`${String(step+1).padStart(2,"0")} / 05`;
  $("#explainerBeat").textContent=String(step+1);$("#explainerBeatTitle").textContent=beat.title;
  $("#explainerBeatText").textContent=beat.text;$("#explainerProgress").textContent=beat.step;
  $$("[data-explainer-step]").forEach(button=>{if(Number(button.dataset.explainerStep)===step)button.setAttribute("aria-current","step");else button.removeAttribute("aria-current")});
}
function stopExplainer(){if(explainerTimer){clearInterval(explainerTimer);explainerTimer=null}const button=$("#explainerPlay");button.textContent="Play walkthrough";button.setAttribute("aria-pressed","false")}
$("#explainerPlay").addEventListener("click",e=>{
  if(explainerTimer){stopExplainer();return}
  showExplainerStep(Number($("#explainerStage").dataset.step||0));
  e.currentTarget.textContent="Pause walkthrough";e.currentTarget.setAttribute("aria-pressed","true");
  explainerTimer=setInterval(()=>showExplainerStep(Number($("#explainerStage").dataset.step||0)+1),12000);
});
$$('[data-explainer-step]').forEach(button=>button.addEventListener("click",()=>{showExplainerStep(Number(button.dataset.explainerStep));stopExplainer()}));
document.addEventListener("visibilitychange",()=>{if(document.hidden)stopExplainer()});

const useCases={
  retail:{title:"Explain a sudden sales dip",description:"An analytics assistant may need a period comparison, then inventory or campaign context to investigate the change.",task:"Why did sales drop last week, and which products were affected?",tools:["compare_periods","get_revenue","get_stock"]},
  support:{title:"Check an order before answering",description:"A support agent may need the customer record, order state, and policy capability before responding to a refund question.",task:"Does this returned order qualify for a refund?",tools:["lookup_customer","get_order","check_eligibility"]},
  developer:{title:"Investigate a code change",description:"A developer agent may need repository search, file inspection, and a related issue or pull request before proposing a fix.",task:"Find the retry logic and check whether an open issue reports failures there.",tools:["search_code","get_file_contents","search_issues"]},
  finance:{title:"Review a reconciliation exception",description:"An operations assistant may need transaction lookup, account context, and reconciliation rules to explain a discrepancy.",task:"Find unmatched transactions for this period and summarize the exceptions.",tools:["list_transactions","get_account","reconcile_period"]},
};
function showUseCase(id){
  const data=useCases[id];if(!data)return;const panel=$("#usecase-panel");panel.setAttribute("aria-labelledby",`usecase-tab-${id}`);
  $("#usecaseTitle").textContent=data.title;$("#usecaseDescription").textContent=data.description;$("#usecaseTask").textContent=`“${data.task}”`;
  $("#usecaseCapabilities").innerHTML=data.tools.map(tool=>`<code>${esc(tool)}</code>`).join("");
  $$('[data-usecase]').forEach(button=>button.setAttribute("aria-selected",String(button.dataset.usecase===id)));
  panel.classList.remove("usecase-enter");void panel.offsetWidth;panel.classList.add("usecase-enter");
}
$$('[data-usecase]').forEach((button,index,buttons)=>{
  button.addEventListener("click",()=>showUseCase(button.dataset.usecase));
  button.addEventListener("keydown",event=>{let next=null;if(event.key==="ArrowRight")next=(index+1)%buttons.length;else if(event.key==="ArrowLeft")next=(index+buttons.length-1)%buttons.length;else if(event.key==="Home")next=0;else if(event.key==="End")next=buttons.length-1;if(next!==null){event.preventDefault();buttons[next].focus();showUseCase(buttons[next].dataset.usecase)}});
});
function setContext7LibraryState(hasLibraryId){
  const graph=$("#conditionalGraph");graph.dataset.state=hasLibraryId?"known":"missing";
  $("#libraryIdMissing").setAttribute("aria-pressed",String(!hasLibraryId));
  $("#libraryIdKnown").setAttribute("aria-pressed",String(hasLibraryId));
  $("#resolverNodeLabel").textContent=hasLibraryId?"PREREQUISITE EDGE SKIPPED":"RESOLVER REQUIRED";
  $("#conditionalStatus").textContent=hasLibraryId?"Resolver prerequisite skipped":"Resolver needed";
  $("#conditionalSequence").textContent=hasLibraryId
    ?"Use /facebook/react; query documentation directly."
    :"Resolve library ID first, then query documentation.";
  $("#knownLibrary").hidden=!hasLibraryId;
}
$("#libraryIdMissing").addEventListener("click",()=>setContext7LibraryState(false));
$("#libraryIdKnown").addEventListener("click",()=>setContext7LibraryState(true));

async function loadHealth(){
  const dot=$("#healthDot"),text=$("#healthText"),apiText=$("#apiState");
  try{const x=await api("/api/health");dot.className="ok";text.textContent="Connected";apiText.textContent=`${Number(x.probe_ms).toFixed(0)} ms`;$("#overviewDataset").textContent="Olist historical orders"}
  catch(e){dot.className="error";text.textContent="Unavailable";apiText.textContent="offline";apiText.previousElementSibling?.classList.add("error");}
  try{state.agentStatus=await api("/api/agent/status");updateModeNote()}catch{}
}
async function loadOrders(){
  try{const x=await api("/api/orders?limit=30");state.orders=x.orders||[];const options=state.orders.map((o,i)=>`<option value="${esc(o.order_id)}" ${i===0?"selected":""}>${esc(o.order_id)}${o.status?` · ${esc(o.status)}`:""}</option>`).join("");
    $("#orderSelect").innerHTML=options||'<option value="">No historical orders available</option>';
    $("#graphOrder").innerHTML='<option value="">Select an Olist order</option>'+options;
    if(state.orders.length){$("#graphOrder").value=state.orders[0].order_id;}
    const ds=await api("/api/dataset/status").catch(()=>null);if(ds)$("#overviewDataset").textContent=`Olist · ${ds.order_count??ds.orders??"historical"} orders`;
  }catch(e){$("#orderSelect").innerHTML=`<option value="">Dataset unavailable</option>`;$("#runError").hidden=false;$("#runError").textContent=e.message}
}
function updateModeNote(){
  const note=$("#providerNote"),stamp=$("#playModeStamp"),modeButton=$(`[data-mode="${state.mode}"]`);
  $$(".segmented button").forEach(b=>b.classList.toggle("selected",b===modeButton));
  if(state.mode==="fixture") {note.textContent="Deterministic fixture · repeatable Olist tool runner. No model provider is called.";note.classList.remove("agent");stamp.textContent="DETERMINISTIC FIXTURE";stamp.className="mode-stamp fixture"}
  else {note.textContent="Live agent mode uses the server-configured model and may incur usage. There is no fixture fallback.";note.classList.add("agent");stamp.textContent="LIVE AGENT";stamp.className="mode-stamp";$("#retrievalSelect").value="graph";$("#retrievalSelect").disabled=true}
  if(state.mode==="fixture")$("#retrievalSelect").disabled=false;
  $("#runTask").classList.toggle("agent",state.mode==="agent");
}
$$('.segmented button').forEach(b=>b.addEventListener("click",()=>{state.mode=b.dataset.mode;updateModeNote()}));
$$('[data-task]').forEach(b=>b.addEventListener("click",()=>$("#taskInput").value=b.dataset.task));

function resetRunView(){
  $("#resultTitle").textContent="Running workflow";$("#resultMeta").textContent="The backend is retrieving context and executing the selected workflow.";
  $("#outcomeBadge").textContent="RUNNING";$("#outcomeBadge").className="outcome-badge neutral";
  $("#answerText").textContent="Waiting for grounded tool output…";$("#answerText").className="answer-text placeholder";
  $("#objectiveList").innerHTML='<span class="empty-state">Waiting for objective verification.</span>';
  ["metricTools","metricContext","metricLatency","metricEntity"].forEach(id=>$("#"+id).textContent="—");
  $$(".workflow-step").forEach((el,i)=>{el.classList.toggle("done",i===0);el.querySelector("small").textContent=i===0?"Submitted":"Waiting"});
  ["pathView","selectedToolView","callView","traceView"].forEach(id=>$("#"+id).innerHTML='<span class="empty-state">Awaiting backend result.</span>');
}
function outcomeClass(code){return ({SUCCESS:"success",PARTIAL:"partial",BLOCKED:"blocked",FAILURE:"failure",UNVERIFIED:"unverified"})[code]||"neutral"}
function renderExecution(x){
  const outcome=x.outcome||{},code=outcome.code||"UNVERIFIED",retrieved=x.selected_tools||[],calls=x.tool_outputs||[],metrics=x.metrics||{},retrieval=x.retrieval||{},exposed=x.execution?.tools_exposed||retrieved.map(t=>t.key),called=x.execution?.tools_called||calls.map(c=>c.tool);
  $("#resultTitle").textContent=`${code} · ${outcome.verified_objectives??0}/${outcome.total_objectives??0} objectives verified`;
  $("#resultMeta").textContent=`${x.execution_mode==="agent"?"Live agent":"Deterministic fixture"} · ${x.method||"graph"} retrieval · ${x.task||""}`;
  $("#outcomeBadge").textContent=code;$("#outcomeBadge").className=`outcome-badge ${outcomeClass(code)}`;
  $("#metricTools").textContent=`${retrieved.length} / ${called.length}`;
  $("#metricContext").textContent=`${retrieval.context_tokens_est??metrics.context_tokens_est??"—"} tok`;
  $("#metricLatency").textContent=`${metrics.retrieval_ms??retrieval.retrieval_ms??"—"} / ${metrics.end_to_end_ms??"—"} ms`;
  $("#metricEntity").textContent=(retrieval.entity_resolved??metrics.entity_resolution_correct)?"Matched":"Unresolved";
  const answer=x.answer||"No answer was returned.";$("#answerText").textContent=answer;$("#answerText").className="answer-text";
  const objectives=outcome.objectives||[];$("#objectiveCount").textContent=`${outcome.verified_objectives??0} / ${outcome.total_objectives??objectives.length} verified`;
  $("#objectiveList").innerHTML=objectives.length?objectives.map(o=>{const ok=o.answered&&o.factually_correct===true&&o.evidence_sufficient===true;const icon=ok?"✓":o.evidence_sufficient===false?"!":"?";return `<div class="objective-row"><span class="objective-mark ${ok?"":"no"}">${icon}</span><b>${esc(o.label||o.id)}</b><p>${esc(o.reason||"No evaluator explanation returned.")}${o.supporting_tool?` · Evidence: ${esc(o.supporting_tool)}${o.evidence_source?` (${esc(o.evidence_source)})`:""}`:""}</p></div>`}).join(""):'<span class="empty-state">No objective rows returned by the evaluator.</span>';
  const path=x.paths||[];$("#pathCount").textContent=`${path.length} relationships`;
  $("#pathView").innerHTML=path.length?path.map(e=>`<div class="path-row"><span class="path-node">${esc(e.from)}</span><span class="path-arrow">—${esc(e.type)}→</span><span class="path-node">${esc(e.to)}</span></div>`).join(""):'<span class="empty-state">This retrieval strategy did not return graph relationships.</span>';
  $("#toolCount").textContent=`${retrieved.length} retrieved`;
  $("#selectedToolView").innerHTML=retrieved.length?retrieved.map(t=>`<article class="tool-row"><div class="tool-row-head"><code>${esc(t.key)}</code><span class="subtle">${esc(t.execution_status||t.server||"")}</span></div><p>${esc(t.description||"")}</p><div class="tool-tags"><span>skill · ${esc(t.skill||"")}</span><span>requires · ${esc((t.dependencies||[]).join(", ")||"none")}</span><span class="provenance">${esc(t.source||"registered tool")}</span></div></article>`).join(""):'<span class="empty-state">No tools retrieved.</span>';
  $("#callCount").textContent=`${calls.length} calls`;
  $("#callView").innerHTML=calls.length?calls.map(c=>`<article class="call-row"><span class="call-symbol ${c.error?"fail":""}">${c.error?"!":"✓"}</span><div><code>${esc(c.tool||"tool")}</code><p>Arguments: ${esc(JSON.stringify(c.arguments||{}))}</p><details><summary class="subtle">${c.error?"Failure":"Returned data"}</summary><pre>${esc(JSON.stringify(c.result??c.error??c,null,2))}</pre></details></div></article>`).join(""):'<span class="empty-state">No tool calls were executed.</span>';
  const trace=x.trace||[];$("#traceView").innerHTML=trace.length?trace.map(t=>`<div class="trace-row"><code>${esc(t.step||"step")}</code><span>${esc(t.message||JSON.stringify(t))}</span></div>`).join(""):'<span class="empty-state">No execution trace returned.</span>';
  const steps=$$(".workflow-step");steps.forEach((el,i)=>{const labels=["Task received",x.method==="graph"?`${exposed.length} tools exposed`:`${x.method} selection`,`${called.length} calls executed`,`${outcome.verified_objectives??0}/${outcome.total_objectives??0} verified`];el.classList.toggle("done",i===0||(i===1&&exposed.length>0)||(i===2&&calls.length>0)||(i===3&&!!outcome.code));el.querySelector("small").textContent=labels[i]});
}
$("#runTask").addEventListener("click",async()=>{
  const button=$("#runTask"),orderId=$("#orderSelect").value;
  let task=$("#taskInput").value.trim();
  if(!orderId){$("#runError").hidden=false;$("#runError").textContent="Choose an available historical order first.";return}
  if(task.length<8){$("#runError").hidden=false;$("#runError").textContent="Enter a task with at least 8 characters.";return}
  task=task.replace(/\b[0-9a-f]{32}\b/gi,orderId);if(!/\b[0-9a-f]{32}\b/i.test(task))task+=` Order ${orderId}.`;
  $("#taskInput").value=task;$("#runError").hidden=true;button.disabled=true;resetRunView();
  try{const x=await api("/api/run",{method:"POST",body:JSON.stringify({task,method:$("#retrievalSelect").value,execution_mode:state.mode,catalog_size:100})});renderExecution(x)}
  catch(e){$("#resultTitle").textContent="Workflow did not complete";$("#resultMeta").textContent="The backend returned an error. No alternate execution mode was run.";$("#outcomeBadge").textContent="ERROR";$("#outcomeBadge").className="outcome-badge failure";$("#answerText").textContent=e.message;$("#answerText").className="answer-text";$("#runError").hidden=false;$("#runError").textContent=e.message;$$(".workflow-step").forEach((el,i)=>{el.querySelector("small").textContent=i===0?"Submitted":i===1?"Failed":"Not run"})}
  finally{button.disabled=false}
});

function graphLayout(nodes,edges,width=1240,height=680){
  const centers={Agent:[.18,.46],TaskType:[.30,.18],Skill:[.38,.40],Tool:[.51,.56],MCPServer:[.72,.34],Entity:[.77,.73]};
  const degree=new Map(nodes.map(n=>[n.id,0]));edges.forEach(e=>{degree.set(e.from,(degree.get(e.from)||0)+1);degree.set(e.to,(degree.get(e.to)||0)+1)});
  const buckets=new Map(),points=new Map();
  nodes.forEach(n=>{const center=centers[n.type]||[.5,.5],bucket=buckets.get(n.type)||0;buckets.set(n.type,bucket+1);let hash=0;for(const ch of n.id)hash=(hash*31+ch.charCodeAt(0))>>>0;const angle=bucket*2.399963+hash%100/100,radius=nodes.length>18?35+Math.sqrt(bucket)*28:30+bucket*15;points.set(n.id,{x:center[0]*width+Math.cos(angle)*radius,y:center[1]*height+Math.sin(angle)*radius,cx:center[0]*width,cy:center[1]*height,r:10+Math.min(13,(degree.get(n.id)||0)*1.5),degree:degree.get(n.id)||0})});
  for(let step=0;step<90;step++){
    const force=new Map(nodes.map(n=>[n.id,{x:0,y:0}]));
    for(let i=0;i<nodes.length;i++)for(let j=i+1;j<nodes.length;j++){const a=points.get(nodes[i].id),b=points.get(nodes[j].id),dx=a.x-b.x,dy=a.y-b.y,d=Math.max(1,Math.hypot(dx,dy)),minimum=a.r+b.r+31;if(d<minimum){const push=(minimum-d)*.09/d,fa=force.get(nodes[i].id),fb=force.get(nodes[j].id);fa.x+=dx*push;fa.y+=dy*push;fb.x-=dx*push;fb.y-=dy*push}}
    edges.forEach(e=>{const a=points.get(e.from),b=points.get(e.to);if(!a||!b)return;const dx=b.x-a.x,dy=b.y-a.y,d=Math.max(1,Math.hypot(dx,dy)),pull=(d-115)*.0015,fa=force.get(e.from),fb=force.get(e.to);fa.x+=dx*pull;fa.y+=dy*pull;fb.x-=dx*pull;fb.y-=dy*pull});
    nodes.forEach(n=>{const p=points.get(n.id),f=force.get(n.id);p.x=Math.max(36,Math.min(width-38,p.x+f.x+(p.cx-p.x)*.018));p.y=Math.max(36,Math.min(height-36,p.y+f.y+(p.cy-p.y)*.018))});
  }
  return points;
}
function graphNodeMarkup(node,pos,dim,selected,focused){
  const color=nodeColors[node.type]||"#9bb88a",label=node.label||node.id,display=label.length>27?label.slice(0,25)+"…":label,r=pos.r;
  return `<g class="graph-node ${dim?"dim":""} ${selected?"selected":""} ${focused?"focused":""}" data-node="${esc(node.id)}" tabindex="0" role="button" aria-label="Inspect ${esc(node.type)} ${esc(label)}"><title>${esc(label)} · ${esc(node.type)} · degree ${pos.degree}</title><circle class="node-halo" cx="${pos.x}" cy="${pos.y}" r="${r+5}" fill="${color}"/><circle class="node-shape" cx="${pos.x}" cy="${pos.y}" r="${r}" fill="${color}"/><text class="node-label" x="${pos.x+r+8}" y="${pos.y+4}">${esc(display)}</text></g>`;
}
function renderGraph(){
  if(!state.graph)return;const raw=state.graph,nodes=raw.nodes||[],edges=raw.edges||[],query=$("#graphSearch").value.trim().toLowerCase(),type=$("#nodeFilter").value,edgeType=$("#edgeFilter").value;
  const types=[...new Set(edges.map(e=>e.type))].sort();$("#edgeFilter").innerHTML='<option value="all">All relationships</option>'+types.map(t=>`<option value="${esc(t)}" ${edgeType===t?"selected":""}>${esc(t.replaceAll("_"," "))}</option>`).join("");
  const nodeMap=new Map(nodes.map(n=>[n.id,n]));
  const visibleNodes=nodes.filter(n=>(type==="all"||n.type===type)&&(!query||`${n.id} ${n.type} ${JSON.stringify(n.metadata||{})}`.toLowerCase().includes(query)));
  const visibleIds=new Set(visibleNodes.map(n=>n.id)),visibleEdges=edges.filter(e=>(edgeType==="all"||e.type===edgeType)&&visibleIds.has(e.from)&&visibleIds.has(e.to));
  const width=1240,maxY=680,positions=graphLayout(visibleNodes,visibleEdges,width,maxY);let svg=`<svg class="graph-svg" viewBox="0 0 ${width} ${maxY}" xmlns="http://www.w3.org/2000/svg" aria-label="HydraDB retrieved relationship graph"><defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#b5c98a"/></marker></defs><g class="graph-world" transform="translate(${state.graphPan.x} ${state.graphPan.y}) scale(${state.graphScale})">`;
  const neighborhood=new Set();if(state.graphFocus){neighborhood.add(state.graphFocus);visibleEdges.forEach(e=>{if(e.from===state.graphFocus)neighborhood.add(e.to);if(e.to===state.graphFocus)neighborhood.add(e.from)})}
  visibleEdges.forEach(e=>{const a=positions.get(e.from),b=positions.get(e.to);if(!a||!b)return;const dx=b.x-a.x,dy=b.y-a.y,d=Math.max(1,Math.hypot(dx,dy)),x1=a.x+dx/d*a.r,y1=a.y+dy/d*a.r,x2=b.x-dx/d*(b.r+7),y2=b.y-dy/d*(b.r+7),midX=(x1+x2)/2,midY=(y1+y2)/2,dim=state.graphFocus&&!neighborhood.has(e.from)&&!neighborhood.has(e.to),showLabel=state.graphFocus&&(e.from===state.graphFocus||e.to===state.graphFocus);svg+=`<g class="graph-edge"><title>${esc(e.from)} —${esc(e.type)}→ ${esc(e.to)}</title><path class="edge-line ${esc(e.type)} ${dim?"dim":""}" marker-end="url(#arrow)" d="M ${x1} ${y1} L ${x2} ${y2}"/>${showLabel?`<text class="edge-label" x="${midX}" y="${midY-5}" text-anchor="middle">${esc(e.type)}</text>`:""}</g>`});
  visibleNodes.forEach(n=>{const p=positions.get(n.id),dim=!!(state.graphFocus&&!neighborhood.has(n.id));svg+=graphNodeMarkup(n,p,dim,n.id===state.selectedNode,n.id===state.graphFocus)});
  svg+=`</g></svg>`;$("#graphCanvas").innerHTML=svg;$("#graphTitle").textContent=raw.skills?.map(s=>s.skill).join(" · ")||"Retrieved graph neighborhood";$("#graphStatus").textContent=`${visibleNodes.length} nodes · ${visibleEdges.length} relationships · ${raw.retrieval_ms??0} ms retrieval`;
  $("#graphLegend").innerHTML=[...new Set(nodes.map(n=>n.type))].map(t=>`<span class="legend-item"><i class="legend-dot ${esc(t)}" style="background:${nodeColors[t]||"#778"}"></i>${esc(t)}</span>`).join("");
  $$(".graph-node",$("#graphCanvas")).forEach(g=>{g.addEventListener("click",()=>selectGraphNode(g.dataset.node));g.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();selectGraphNode(g.dataset.node)}})});
  $(".graph-svg",$("#graphCanvas")).addEventListener("wheel",e=>{e.preventDefault();state.graphScale=Math.max(.55,Math.min(1.8,state.graphScale+(e.deltaY<0?.08:-.08)));renderGraph()},{passive:false});
  const world=$(".graph-world",$("#graphCanvas"));world.addEventListener("pointerdown",e=>{if(e.target.closest(".graph-node"))return;state.graphPointer={x:e.clientX,y:e.clientY,pan:{...state.graphPan}};world.setPointerCapture(e.pointerId)});world.addEventListener("pointermove",e=>{if(!state.graphPointer)return;const rect=$("#graphCanvas").getBoundingClientRect();state.graphPan={x:state.graphPointer.pan.x+(e.clientX-state.graphPointer.x)*1240/rect.width/state.graphScale,y:state.graphPointer.pan.y+(e.clientY-state.graphPointer.y)*680/rect.height/state.graphScale};world.setAttribute("transform",`translate(${state.graphPan.x} ${state.graphPan.y}) scale(${state.graphScale})`)});world.addEventListener("pointerup",()=>{state.graphPointer=null});
  if(state.selectedNode&&nodeMap.has(state.selectedNode))renderInspector(nodeMap.get(state.selectedNode),visibleEdges,nodeMap);
}
function selectGraphNode(id){state.selectedNode=id;state.graphFocus=id;const node=state.graph?.nodes?.find(n=>n.id===id);if(node)renderInspector(node,state.graph.edges||[],new Map(state.graph.nodes.map(n=>[n.id,n])));renderGraph()}
function renderInspector(node,edges,nodeMap){
  $("#inspectorTitle").textContent=node.id;const m=node.metadata||{},related=edges.filter(e=>e.from===node.id||e.to===node.id);
  $("#inspectorBody").innerHTML=`<div class="inspect-type">${esc(node.type)}</div><h3 class="inspect-name">${esc(m.name||node.label||node.id)}</h3>${m.description?`<p class="inspect-description">${esc(m.description)}</p>`:""}<div class="inspect-section"><h4>Node identifier</h4><pre>${esc(node.id)}</pre></div>${node.type==="Tool"?`<div class="inspect-section"><h4>Logical server · provenance</h4><div class="inspect-links"><span>${esc(m.server||"unknown server")}</span><span>${esc(m.execution_provenance||"registered")}</span></div></div><div class="inspect-section"><h4>Input schema</h4><pre>${esc(typeof m.input_schema==="string"?m.input_schema:JSON.stringify(m.input_schema||{},null,2))}</pre></div><div class="inspect-section"><h4>Declared prerequisites</h4><div class="inspect-links">${(m.dependencies||[]).map(d=>`<span>${esc(d)}</span>`).join("")||"<span>none declared</span>"}</div></div>`:""}<div class="inspect-section"><h4>Connected relationships (${related.length})</h4><div class="inspect-links">${related.map(e=>`<span>${esc(e.from===node.id?`→ ${e.type} → ${e.to}`:`${e.from} → ${e.type} →`)}</span>`).join("")||"<span>No visible relationship</span>"}</div></div><div class="inspect-section"><button class="button secondary small-button" id="focusNeighbors">${state.graphFocus===node.id?"Clear neighborhood focus":"Focus immediate neighbors"}</button></div>`;
  $("#focusNeighbors").addEventListener("click",()=>{state.graphFocus=state.graphFocus===node.id?null:node.id;renderGraph()});
}
async function loadGraph(){
  const task=$("#graphTask").value.trim()||"What is the status of this order?",order=$("#graphOrder").value;
  $("#graphCanvas").innerHTML='<div class="graph-loading">Reading the bounded graph route from HydraDB…</div>';$("#graphStatus").textContent="Querying HydraDB";
  try{const url=new URL("/api/graph/explore",location.origin);url.searchParams.set("task",task);if(order){url.searchParams.set("order_id",order);if(!/\b[0-9a-f]{32}\b/i.test(task))url.searchParams.set("task",`${task} Order ${order}.`)}state.graph=await api(url.pathname+url.search);state.graphFocus=null;state.graphPan={x:0,y:0};state.graphScale=1;state.selectedNode=null;$("#inspectorTitle").textContent="Select a node";$("#inspectorBody").innerHTML='<div class="inspector-empty"><span>⌘</span><p>Choose a node in the graph to inspect its details and connected relationships.</p></div>';renderGraph()}
  catch(e){state.graph=null;$("#graphCanvas").innerHTML=`<div class="graph-loading">${esc(e.message)}</div>`;$("#graphStatus").textContent="Graph query failed"}
}
$("#exploreGraph").addEventListener("click",loadGraph);$("#graphSearch").addEventListener("input",renderGraph);$("#nodeFilter").addEventListener("change",renderGraph);$("#edgeFilter").addEventListener("change",renderGraph);
$("#graphOrder").addEventListener("change",()=>{});
$("#graphReset").addEventListener("click",()=>{state.graphFocus=null;state.selectedNode=null;state.graphPan={x:0,y:0};state.graphScale=1;renderGraph();$("#inspectorTitle").textContent="Select a node"});
$("#zoomIn").addEventListener("click",()=>{state.graphScale=Math.min(1.8,state.graphScale+.12);renderGraph()});$("#zoomOut").addEventListener("click",()=>{state.graphScale=Math.max(.55,state.graphScale-.12);renderGraph()});$("#fitGraph").addEventListener("click",()=>{state.graphScale=1;state.graphPan={x:0,y:0};renderGraph()});

function selectedKeysFromRoute(route){return (route?.tools||[]).map(t=>t.key)}
function learningStage(title,number,body){return `<article class="learn-stage"><div class="learn-stage-head"><small>${number}</small><b>${esc(title)}</b></div><div class="learn-stage-body">${body}</div></article>`}
function renderLearning(x,mode){
  const states=x.graph_states||{},routes=x.retrieval_states||{},base=routes.baseline,withheld=routes.withheld,after=routes.heldout_retest,experiment=x.relationship_experiment||{},rollback=x.rollback_verification||{};
  const edge=`${experiment.edge||"order.items → order.details"}`;
  const dependency=(base?.edges||[]).find(e=>e.type==="DEPENDS_ON")||(after?.edges||[]).find(e=>e.type==="DEPENDS_ON");
  const edgeViz=(row,filtered=false)=>row?`<div class="learn-dependency ${filtered?"filtered":""}"><span>${esc(row.from)}</span><i>${filtered?"- - × - -":"→"}</i><span class="${filtered?"not-retrieved":""}">${esc(row.to)}</span><small>${filtered?"persisted edge filtered from this retrieval":"DEPENDS_ON · returned by HydraDB"}</small></div>`:`<div class="learn-dependency filtered"><span>${esc(edge.split(" → ")[0])}</span><i>- - × - -</i><span class="not-retrieved">${esc(edge.split(" → ")[1]||"order.details")}</span><small>dependency relationship not returned</small></div>`;
  const routeView=(route,muted=[])=>{const tools=selectedKeysFromRoute(route);const html=tools.map(t=>'<span class="'+(muted.includes(t)?'not-retrieved':'')+'">'+esc(t)+'</span>').join('')||'<span class="not-retrieved">No executable tools</span>';return `<div class="learn-route">${html}</div>`};
  const toolList=a=>(a||[]).join(", ")||"none";
  const afterTools=x.after?.selected_tools||[];
  const baselineBody=`<p>Original persisted relationship and baseline route returned by HydraDB.</p>${edgeViz(dependency)}${base?routeView(base):""}<div class="learn-metric"><span>Relationship state</span><b>${states.baseline?.edge_exists===false?"missing":states.baseline?.edge_exists?"exists":"read"}</b></div><div class="learn-metric"><span>Training order</span><b>${esc(x.training_order_id||"—")}</b></div>`;
  const failBody=`<p>Only the training retrieval excludes the existing edge. No graph write occurs.</p>${edgeViz(dependency,true)}${withheld?routeView(withheld,["order.details"]):""}<div class="learn-metric"><span>Training success</span><b>${x.before?.success?"yes":"no"}</b></div><div class="learn-metric"><span>Dependency failure</span><b>${esc((x.before?.dependency_failures||[]).map(d=>d.tool+" missing "+d.missing_dependency).join("; ")||"none reported")}</b></div>`;
  const correctionBody=`<p>The held-out route returns the prerequisite relationship; execution remains ordered by the dependency.</p>${edgeViz(dependency)}${after?routeView(after):""}<div class="learn-metric"><span>Shared edge written</span><b>no · retrieval filter only</b></div><div class="learn-metric"><span>Validation</span><b>${esc(x.proposal?.validation||"execution evidence")}</b></div>`;
  const retestBody=`<p>A distinct held-out order is routed without the exclusion.</p>${after?routeView(after):`<div class="learn-route">${afterTools.map(t=>`<span>${esc(t)}</span>`).join("")||"<span>not run</span>"}</div>`}<div class="learn-metric"><span>Held-out order</span><b>${esc(x.heldout_order_id||"—")}</b></div><div class="learn-metric"><span>Verified tool execution</span><b>${x.after?.success?"success":"not verified"}</b></div><div class="learn-metric"><span>Tools selected</span><b>${esc(toolList(afterTools))}</b></div>`;
  const rollbackBody=`<p>Readback confirms the shared dependency relationship matches its initial state.</p><div class="learn-metric"><span>Rollback verification</span><b>${rollback.verified&&rollback.unchanged_from_baseline?"verified":"not verified"}</b></div><div class="learn-metric"><span>Edge write</span><b>${rollback.edge_written?"yes":"no"}</b></div><div class="learn-metric"><span>Semantics</span><b>persisted graph unchanged</b></div>`;
  const banner=mode==="fixture"?`<div class="learning-banner">DETERMINISTIC FIXTURE RUN · no Groq calls · retrieval-filter experiment only. The relationship ${esc(edge)} remained unchanged in HydraDB.</div>`:`<div class="learning-banner">REAL GROQ RUN · provider-selected calls · bounded pilot. No fixture fallback. The persisted relationship was verified unchanged.</div>`;
  $("#learningResult").innerHTML=`<div class="learning-outcome">${banner}${learningStage("Persisted baseline","01 · GRAPH STATE",baselineBody)}${learningStage("Prerequisite withheld","02 · OBSERVED FAILURE",failBody)}${learningStage("Correction validated","03 · RETRIEVAL",correctionBody)}${learningStage("Held-out retest","04 · VERIFICATION",retestBody)}${learningStage("Rollback verification","05 · READBACK",rollbackBody)}</div>`;
  $("#learningRaw").textContent=JSON.stringify(x,null,2);$("#learningStatus").textContent=`${mode==="fixture"?"Deterministic":"Real Groq"} run · ${x.state||"completed"} · held-out ${x.after?.success?"passed":"not verified"}.`;
}
async function runLearning(mode){
  const buttons=[$("#runFixtureLearning"),$("#runAgentLearning")];buttons.forEach(b=>b.disabled=true);$("#learningStatus").textContent=mode==="fixture"?"Running deterministic retrieval-filter experiment…":"Calling Groq for the explicitly requested agent experiment…";
  $("#learningResult").innerHTML='<div class="empty-learning"><span>↗</span><h2>Experiment running</h2><p>Waiting for the backend to return observed tool and verification evidence.</p></div>';
  try{const x=await api(mode==="fixture"?"/api/learning/demo":"/api/learning/agent-demo",{method:"POST",body:"{}"});renderLearning(x,mode)}catch(e){$("#learningStatus").textContent=e.message;$("#learningResult").innerHTML=`<div class="empty-learning"><span>!</span><h2>Experiment did not complete</h2><p>${esc(e.message)}</p></div>`}finally{buttons.forEach(b=>b.disabled=false)}
}
$("#runFixtureLearning").addEventListener("click",()=>runLearning("fixture"));$("#runAgentLearning").addEventListener("click",()=>runLearning("agent"));

async function loadRegistry(){
  $("#registryList").innerHTML='<div class="graph-loading">Reading tool metadata from HydraDB…</div>';
  try{const payload=await api("/api/tools");state.tools=payload.tools||[];const skills=[...new Set(state.tools.map(t=>t.skill).filter(Boolean))].sort(),servers=[...new Set(state.tools.map(t=>t.server).filter(Boolean))].sort();$("#registrySkill").innerHTML='<option value="all">All skills</option>'+skills.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join("");$("#registryServer").innerHTML='<option value="all">All servers</option>'+servers.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join("");renderRegistry()}
  catch(e){$("#registryList").innerHTML=`<div class="graph-loading">${esc(e.message)}</div>`;$("#registryCount").textContent="Unavailable"}
}
function renderRegistry(){
  const q=$("#registrySearch").value.trim().toLowerCase(),skill=$("#registrySkill").value,server=$("#registryServer").value,source=$("#registrySource").value;
  const rows=state.tools.filter(t=>(skill==="all"||t.skill===skill)&&(server==="all"||t.server===server)&&(source==="all"||t.execution_status===source)&&JSON.stringify(t).toLowerCase().includes(q));$("#registryCount").textContent=`${rows.length} / ${state.tools.length} tools`;
  $("#registryList").innerHTML=rows.map(t=>{const incoming=state.tools.filter(parent=>(parent.dependencies||[]).includes(t.key)).map(parent=>parent.key);let schema=t.schema;try{schema=typeof schema==="string"?JSON.parse(schema):schema}catch{};return `<article class="registry-card"><div class="registry-card-head"><h3>${esc(t.key)}</h3><button type="button" data-open-tool="${esc(t.key)}">Open in Graph ↗</button></div><p>${esc(t.description||"")}</p><div class="registry-meta"><span>skill · ${esc(t.skill||"—")}</span><span>server · ${esc(t.server||"—")}</span><span class="source">${esc(t.source||t.execution_status||"registered")}</span></div><details><summary>Tool details · schema · relationships</summary><div class="inspect-section"><h4>Input schema</h4><pre>${esc(JSON.stringify(schema,null,2))}</pre></div><div class="inspect-section"><h4>Declared prerequisites</h4><div class="inspect-links">${(t.dependencies||[]).map(d=>`<span>${esc(d)}</span>`).join("")||"<span>none declared</span>"}</div></div><div class="inspect-section"><h4>Incoming dependencies</h4><div class="inspect-links">${incoming.map(d=>`<span>${esc(d)}</span>`).join("")||"<span>none declared</span>"}</div></div><div class="inspect-section"><h4>Provenance</h4><p class="inspect-description">${esc(t.source||"Registered logical tool")}. Output schema is not separately declared by this catalog.</p></div></details></article>`}).join("")||'<div class="graph-loading">No tools match these filters.</div>';
  $$('[data-open-tool]').forEach(button=>button.addEventListener("click",()=>{const tool=state.tools.find(t=>t.key===button.dataset.openTool);if(!tool)return;$("#graphTask").value=taskBySkill[tool.skill]||`Find information using ${tool.key}`;if($("#orderSelect").value)$("#graphOrder").value=$("#orderSelect").value;state.graphFocus=tool.key;navigate("graph");loadGraph().then(()=>{if(state.graph?.nodes.some(n=>n.id===tool.key))selectGraphNode(tool.key)})}));
}
$("#registrySearch").addEventListener("input",renderRegistry);["registrySkill","registryServer","registrySource"].forEach(id=>$("#"+id).addEventListener("change",renderRegistry));

function drawHistoricalBars(){const methods=[{name:"Initial graph",value:0,cls:"initial"},{name:"Corrected graph",value:100,cls:""},{name:"Flat lexical",value:100,cls:"flat"},{name:"Flat + dependency expansion",value:100,cls:"flat"}];$("#benchmarkChart").innerHTML=methods.map(m=>`<div class="bar-group ${m.cls}"><label>${esc(m.name)}</label><div class="bar-track"><div class="bar ${m.value===0?"zero":""}" style="width:${Math.max(m.value,1)}%"></div></div><span class="bar-value">${m.value===0?"0":"3/3"}</span></div>`).join("")}

async function loadDemoCatalogs(){
  const notice=$("#demoNotice");if(!notice)return;
  try{
    const payload=await api("/api/demo/catalogs");state.demoCatalogs=payload.catalogs||[];state.denseAvailable=!!payload.dense_available;
    const select=$("#demoCatalog");select.innerHTML=state.demoCatalogs.map(c=>`<option value="${esc(c.id)}">${esc(c.label)} · ${c.demo?"synthetic demo":"metadata fixture"}</option>`).join("");
    $("#demoStrategy").querySelectorAll('option[value="dense_graph"],option[value="dense_only"]').forEach(o=>{o.disabled=!state.denseAvailable});
    select.addEventListener("change",updateDemoExamples);$("#demoExample").addEventListener("change",()=>{$("#demoTask").value=$("#demoExample").value});
    $("#runDemoRetrieval").addEventListener("click",runDemoRetrieval);updateDemoExamples();notice.textContent=state.denseAvailable?"Read-only catalog fixtures loaded. Dense retrieval is available locally.":"Read-only catalog fixtures loaded. Static graph retrieval is ready; dense modes require the optional local FastEmbed dependency.";
  }catch(e){notice.textContent=`Demo catalogs unavailable: ${e.message}`}
}
function updateDemoExamples(){
  const catalog=state.demoCatalogs?.find(c=>c.id===$("#demoCatalog").value);if(!catalog)return;
  $("#demoExample").innerHTML=catalog.examples.map(x=>`<option>${esc(x)}</option>`).join("");$("#demoTask").value=catalog.examples[0]||"";
}
function renderDemoGraph(result){
  const nodes=result.nodes||[],edges=result.edges||[],tools=nodes.filter(n=>["Tool","KnownTool","MissingTool"].includes(n.type)),others=nodes.filter(n=>!["Tool","KnownTool","MissingTool"].includes(n.type));
  const height=Math.max(280,Math.max(tools.length,others.length)*82+70),toolY=new Map(tools.map((n,i)=>[n.id,70+i*82])),otherY=new Map(others.map((n,i)=>[n.id,70+i*82]));
  const toolX=new Map(tools.map(n=>[n.id,(n.metadata?.why||[]).some(r=>r.toLowerCase().includes("prerequisite"))?650:250])),w=1400;
  let svg=`<svg viewBox="0 0 ${w} ${height}" role="img" aria-label="Actual retrieved capability relationships"><defs><marker id="demo-arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#788764"/></marker></defs>`;
  const coords=id=>{const tool=toolX.has(id);return{x:tool?toolX.get(id):nodes.find(n=>n.id===id)?.type==="Catalog"?1270:970,y:tool?toolY.get(id):otherY.get(id),tool}};
  edges.forEach(edge=>{const a=coords(edge.from),b=coords(edge.to);if(!a.y||!b.y)return;const conditional=edge.type.includes("CONDITIONAL"),x1=a.x+(a.tool?140:130),x2=b.x-(b.tool?140:130);svg+=`<g><title>${esc(edge.from)} — ${esc(edge.type)} → ${esc(edge.to)}</title><path class="demo-edge ${conditional?"conditional":""}" d="M${x1} ${a.y} C${x1+90} ${a.y},${x2-90} ${b.y},${x2} ${b.y}" marker-end="url(#demo-arrow)"/><text x="${(x1+x2)/2}" y="${(a.y+b.y)/2-8}" class="demo-edge-label">${esc(edge.type.replaceAll("_"," "))}</text></g>`});
  tools.forEach(node=>{const y=toolY.get(node.id),x=toolX.get(node.id),reason=(node.metadata?.why||[]).join(" · "),prerequisite=reason.toLowerCase().includes("prerequisite"),kind=node.type==="MissingTool"?"MISSING PREREQUISITE":prerequisite?"PREREQUISITE TOOL":"RETRIEVED TOOL";svg+=`<g class="demo-node ${node.type==="MissingTool"?"missingtool":prerequisite?"prerequisite":"root"}" tabindex="0"><title>${esc(node.id)}\n${esc(node.metadata?.description||"")}\nWhy: ${esc(reason||"No selection reason supplied")}</title><rect x="${x-140}" y="${y-26}" width="280" height="54" rx="10"/><text class="demo-node-kind" x="${x-126}" y="${y-7}">${kind}</text><text class="demo-node-label" x="${x-126}" y="${y+12}">${esc(node.label||node.id)}</text></g>`});
  others.forEach(node=>{const y=otherY.get(node.id),x=node.type==="Catalog"?1270:970;svg+=`<g class="demo-node ${node.type.toLowerCase()}" tabindex="0"><title>${esc(node.type)} · ${esc(node.id)}</title><rect x="${x-130}" y="${y-23}" width="260" height="46" rx="9"/><text class="demo-node-kind" x="${x-115}" y="${y-4}">${esc(node.type.toUpperCase())}</text><text class="demo-node-label" x="${x-115}" y="${y+14}">${esc(node.label||node.id)}</text></g>`});
  svg+=`</svg>`;$("#demoGraph").innerHTML=svg;
}
function renderDemoResult(result,catalog){
  const selectedNodes=(result.nodes||[]).filter(n=>n.type==="Tool"||n.type==="KnownTool"),selectedIds=new Set(selectedNodes.map(n=>n.id));
  const fullTools=catalog.tools,selectedTools=fullTools.filter(t=>selectedIds.has(t.key));
  const fullTokens=result.full_catalog_estimated_tool_context_tokens??catalog.estimated_tool_context_tokens;
  const selectedTokens=result.estimated_tool_context_tokens,delta=fullTokens-selectedTokens;
  $("#demoFullCount").textContent=`${fullTools.length} tools · ${fullTokens.toLocaleString()} est. tokens`;
  $("#demoSelectedCount").textContent=`${selectedTools.length} tools · ${selectedTokens.toLocaleString()} est. tokens`;
  $("#demoSavings").textContent=delta>=0?`${delta.toLocaleString()} fewer est. tokens`:`${Math.abs(delta).toLocaleString()} more est. tokens`;
  $("#demoComparison").hidden=false;$("#demoResult").hidden=false;
  $("#demoResultTitle").textContent=`${selectedTools.length} of ${fullTools.length} tools selected`;
  const complete=!!result.complete;const missing=result.missing_dependencies||[],omitted=result.omitted_tool_ids||[],mode=$("#demoStrategy").value;
  const chip=$("#demoComplete");chip.textContent=missing.length?"MISSING DECLARED PREREQUISITE":omitted.length?"CANDIDATES OMITTED BY TOOL BUDGET":complete?"DECLARED PREREQUISITES SATISFIED":"INCOMPLETE RETRIEVAL";chip.className=`completion-chip ${complete?"complete":"incomplete"}`;
  const missingBox=$("#demoMissing"),notes=[];if(missing.length)notes.push(`Missing prerequisites: ${missing.join(", ")}`);if(omitted.length)notes.push(`Other candidates omitted by the tool budget: ${omitted.join(", ")}`);missingBox.hidden=!notes.length;missingBox.textContent=notes.join(" · ");
  renderDemoGraph(result);
  $("#demoToolList").innerHTML=selectedNodes.map(node=>{const why=(node.metadata?.why||[]).join("; ")||"Known or supplied context";return `<details><summary><code>${esc(node.id)}</code><span>${esc(why)}</span></summary><p>${esc(node.metadata?.description||"")}</p><pre>${esc(JSON.stringify(node.metadata?.input_schema||{},null,2))}</pre></details>`}).join("")||'<p class="empty-state">No tools were selected for this request.</p>';
  const ctx7=result.catalog==="developer-tools"&&/context7|react|documentation|docs/i.test($("#demoTask").value);
  let condition="No conditional dependency applies to this task.";
  if(ctx7){const hasId=/\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+/.test($("#demoTask").value);condition=hasId?"Context7 library ID is already present; the resolver can be skipped.":"No Context7 library ID was supplied; the conditional resolver is needed before query-docs."}
  const sdkMode=mode==="static"?'strategy="static"':'strategy="v2", ranking_mode="dense"';
  const sdkNote=mode==="dense_only"?"# Playground-only ablation: the SDK preserves declared prerequisites; this mode intentionally omits graph expansion.\n":"";
  $("#demoTechnical").textContent=JSON.stringify({catalog:catalog.id,catalog_version:result.catalog_version,retrieval_strategy:result.strategy,max_tools:Number($("#demoBudget").value),estimated_context:{method:result.token_estimation_method,full_catalog_tokens:fullTokens,retrieved_tool_tokens:selectedTokens},selected_tool_ids:selectedNodes.map(n=>n.id),selection_reasons:Object.fromEntries(selectedNodes.map(n=>[n.id,n.metadata?.why||[]])),relationships:result.edges,missing_dependencies:missing,complete:result.complete,conditional_prerequisite_note:condition,sdk_example:`from contextgraph import ContextGraph\nwith ContextGraph("http://127.0.0.1:8001") as graph:\n${sdkNote}    result = graph.retrieve(${JSON.stringify($("#demoTask").value)}, catalog=${JSON.stringify(catalog.id)}, max_tools=${Number($("#demoBudget").value)}, ${sdkMode})`},null,2);
  const conditionalEdges=(result.edges||[]).filter(e=>e.type.includes("CONDITIONAL"));
  $("#demoNotice").textContent=`${catalog.source} Retrieval: ${mode}; ${result.retrieval_ms??"—"} ms. ${conditionalEdges.length?"A conditional prerequisite edge was selected.":condition} ${missing.length?`Missing prerequisites: ${missing.join(", ")}.`:""}`;
}
async function runDemoRetrieval(){
  const button=$("#runDemoRetrieval"),catalog=$("#demoCatalog").value,task=$("#demoTask").value.trim(),strategy=$("#demoStrategy").value,maxTools=Number($("#demoBudget").value);
  if(task.length<8){$("#demoNotice").textContent="Enter a task with at least 8 characters.";return}
  if(!Number.isInteger(maxTools)||maxTools<1||maxTools>8){$("#demoNotice").textContent="Tool budget must be a whole number from 1 to 8.";return}
  const definition=state.demoCatalogs?.find(c=>c.id===catalog);if(!definition)return;
  button.disabled=true;button.textContent="Retrieving…";$("#demoNotice").textContent="Running bounded catalog retrieval…";
  try{const result=await api(`/api/demo/retrieve/${encodeURIComponent(catalog)}`,{method:"POST",body:JSON.stringify({task,strategy,max_tools:maxTools})});renderDemoResult(result,definition)}catch(e){$("#demoNotice").textContent=`Retrieval failed: ${e.message}`;$("#demoResult").hidden=true;$("#demoComparison").hidden=true}
  finally{button.disabled=false;button.innerHTML='Retrieve context <span>→</span>'}
}

async function boot(){
  drawHistoricalBars();await Promise.allSettled([loadHealth(),loadOrders(),loadRegistry(),loadDemoCatalogs()]);updateModeNote();
  $("#orderSelect").addEventListener("change",()=>{if(!$("#graphOrder").value)$("#graphOrder").value=$("#orderSelect").value});
}
boot();
