'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const state = {token:'', me:null, project:0, projects:[], view:'overview', generation:0, detailGeneration:0, taskOffset:0, memoryOffset:0, logOffset:0, data:null};
  const size = 25;
  const pages = {
    overview:['Tổng quan','Nhiệm vụ, worker và ngân sách từ trạng thái đã lưu.'],
    office:['AI Office','Agent capabilities và các job đang chạy thực tế.'],
    tasks:['Nhiệm vụ','Hàng đợi, version bản nháp, kiểm duyệt và timeline.'],
    projects:['Dự án','Mọi dữ liệu được giới hạn theo quyền truy cập dự án.'],
    memory:['Memory','Ghi nhớ thủ công có phạm vi; chưa tự học hoặc semantic verification.'],
    approvals:['Phê duyệt','Approval gắn artifact/hash/action/destination và thời hạn.'],
    costs:['Ngân sách / Usage','Usage có provenance từ provider hoặc trạng thái unknown.'],
    logs:['Nhật ký','Sự kiện thực của các nhiệm vụ trong dự án.'],
    settings:['Cài đặt','Trạng thái cấu hình, quyền công cụ, pause và giới hạn project.']
  };
  const canWrite = () => state.me && (state.me.owner || state.me.role === 'editor');
  function element(tag, text, className) { const node=document.createElement(tag); if(text!==undefined)node.textContent=String(text); if(className)node.className=className; return node; }
  function empty(message='Chưa có dữ liệu.') { return element('p',message,'empty'); }
  function chip(status) { const node=element('span',status,'chip '+status); node.dataset.state=status; return node; }
  function notify(message) { $('notice').textContent=message; $('notice').hidden=!message; }
  async function api(path, body, method) {
    const headers={Authorization:'Bearer '+state.token};
    const options={method:method || (body===undefined?'GET':'POST'),headers};
    if(body!==undefined){headers['Content-Type']='application/json';options.body=JSON.stringify(body);}
    const response=await fetch('/api/'+path,options);
    const result=await response.json().catch(()=>({detail:'Phản hồi server không hợp lệ.'}));
    if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'Dữ liệu đầu vào hoặc quyền truy cập không hợp lệ.');
    return result;
  }
  async function safe(action, button) {
    if(button){button.disabled=true;button.dataset.busy='true';}
    try{$('error').hidden=true;await action();}
    catch(error){$('error').textContent=error.message;$('error').hidden=false;}
    finally{if(button&&button.isConnected){delete button.dataset.busy;button.disabled=false;}applyPermissions();}
  }
  function action(label, callback, enabled=true, className='') {
    const button=element('button',label,className);button.disabled=!enabled;
    button.addEventListener('click',()=>safe(callback,button));return button;
  }
  function route(view) {
    state.view=view;
    for(const section of document.querySelectorAll('[data-page]'))section.hidden=section.id!=='view-'+view;
    for(const button of document.querySelectorAll('[data-view]'))button.classList.toggle('active',button.dataset.view===view);
    [$('page-title').textContent,$('page-description').textContent]=pages[view];
  }
  function stat(label,value,caption='') { const card=element('article',undefined,'panel stat');card.append(element('div',label,'muted'),element('div',value,'value'));if(caption)card.append(element('div',caption,'caption'));return card; }
  function table(headers,rows) {
    if(!rows.length)return empty();
    const node=element('table'),head=element('thead'),tr=element('tr');for(const label of headers)tr.append(element('th',label));head.append(tr);node.append(head);
    const body=element('tbody');for(const row of rows){const r=element('tr');for(const value of row)r.append(element('td',value===null||value===undefined?'Chưa biết':value));body.append(r);}node.append(body);return node;
  }
  function applyPermissions() {
    for(const id of ['add-task','add-memory'])$(id).disabled=!canWrite()||$(id).dataset.busy==='true';
    for(const id of ['add-project','save-budget','pause-project','toggle-generation','worker-tick'])$(id).disabled=!state.me?.owner||$(id).dataset.busy==='true';
    if(state.data?.overview.paused)$('worker-tick').disabled=true;
  }
  function resetProjectView() {
    state.data=null;state.generation++;state.detailGeneration++;
    $('workspace').setAttribute('aria-busy','true');$('workspace').dataset.projectId='';
    $('task-detail').hidden=true;$('task-detail').replaceChildren();
    for(const id of ['stats','attention','tasks','mem','agent-cards','approvals','budget-stats','usage','logs','settings-summary','capability-summary'])$(id).replaceChildren(empty('Đang tải dự án…'));
    $('updated').textContent='Đang tải dữ liệu dự án…';
  }
  async function loadProjects(preferred) {
    let projects=[],offset=0,page;
    do{page=await api('projects?limit=100&offset='+offset);projects.push(...page);offset+=100;}while(page.length===100);
    state.projects=projects;
    $('project').replaceChildren(...projects.map(project=>new Option(project.name,project.id)));
    state.project=projects.some(project=>project.id===preferred)?preferred:(projects[0]?.id||0);
    $('project').value=String(state.project);state.taskOffset=state.memoryOffset=state.logOffset=0;resetProjectView();
  }
  function taskCard(task) {
    const card=element('article',undefined,'task-card');card.dataset.taskId=task.id;
    const meta=element('div',undefined,'row');meta.append(element('small','#'+task.id+' · '+task.agent),chip(task.status));
    card.append(meta,element('p',task.request,'title'),action('Chi tiết / bản nháp',()=>openTask(task)));
    return card;
  }
  function render() {
    const data=state.data, overview=data.overview, counts=overview.tasks, budget=overview.budget;
    $('stats').replaceChildren(stat('Tổng nhiệm vụ',Object.values(counts).reduce((a,b)=>a+b,0)),stat('Worker đang chạy',overview.active_runs,'Lease còn hiệu lực'),stat('Chờ kiểm duyệt',counts.review||0),stat('Bị chặn',(counts.blocked||0)+(counts.failed||0)));
    $('pause-notice').hidden=!overview.paused;
    $('capability-summary').replaceChildren(element('p',data.settings.provider.configured?'Model đã cấu hình: '+data.settings.provider.model:'Model chưa được cấu hình.',data.settings.provider.configured?'':'muted'),element('p','Web research, analytics và publishing chưa sẵn sàng.','muted'));
    const attention=data.tasks.filter(task=>['blocked','failed','review'].includes(task.status));
    $('attention').replaceChildren(...(attention.length?attention.map(taskCard):[empty('Không có mục cần xử lý trong trang hiện tại.')]));
    const filtered=data.tasks.filter(task=>!$('task-filter').value||task.status===$('task-filter').value);
    $('tasks').replaceChildren(...(filtered.length?filtered.map(taskCard):[empty('Không có nhiệm vụ phù hợp trong trang hiện tại.')]));
    $('tasks-prev').disabled=state.taskOffset===0;$('tasks-next').disabled=data.tasks.length<size;
    $('mem').replaceChildren(...(data.memory.length?data.memory.map(memory=>{const node=element('article',undefined,'task-card');node.append(element('p',memory.content),element('small','#'+memory.id+' · manual / legacy · '+memory.created_at));return node;}):[empty('Dự án chưa có Memory.')]));
    $('memory-prev').disabled=state.memoryOffset===0;$('memory-next').disabled=data.memory.length<size;
    $('agent-cards').replaceChildren(...data.agents.map(agent=>{const card=element('article',undefined,'panel agent'),heading=element('div',undefined,'row');card.dataset.agentId=agent.id;heading.append(element('h2',agent.label),chip(agent.state));card.append(heading,element('small','Version '+agent.version+' · '+agent.execution_mode));if(!agent.available)card.append(element('p','Chưa sẵn sàng','muted'));card.append(element('p',agent.capability_note,'muted'));for(const run of agent.active_runs){card.append(element('p','#'+run.task_id+' · '+run.request),action('Xem nhiệm vụ',()=>openTask({id:run.task_id,project_id:overview.project_id})));}return card;}));
    $('project-list').replaceChildren(...state.projects.map(project=>{const card=element('article',undefined,'task-card');card.append(element('h3',project.name),element('p',project.description||'Chưa có mô tả.','muted'));return card;}));
    $('approvals').replaceChildren(...(data.approvals.length?data.approvals.map(approval=>{const card=element('article',undefined,'task-card');card.append(chip(approval.status),element('p','#'+approval.task_id+' · '+approval.action+' → '+approval.destination),element('p','Artifact: '+approval.artifact_version_id,'hash'),element('p','SHA256: '+approval.content_hash,'hash'),element('small','Hết hạn: '+new Date(approval.expires_at*1000).toLocaleString('vi-VN')));if(approval.status==='approved')card.append(action('Thu hồi',async()=>{await api('approvals/'+approval.id+'?project_id='+overview.project_id,undefined,'DELETE');await refresh();},state.me.owner));return card;}):[empty('Chưa có approval được cấp.')]));
    $('budget-stats').replaceChildren(stat('Request đã dùng / giữ chỗ',budget.requests),stat('Output tokens / upper bound',budget.output_tokens),stat('Usage chưa biết',budget.unknown_runs),stat('Chi phí tiền tệ','Chưa tính','Chưa có bảng giá xác minh'));
    $('usage').replaceChildren(table(['Task','Trạng thái','Input token','Output token','Giữ chỗ tối đa','Model'],data.usage.map(row=>['#'+row.task_id,row.state,row.actual_input_tokens,row.actual_output_tokens,row.max_output_tokens,row.model])));
    $('logs').replaceChildren(...(data.events.length?data.events.map(event=>{const item=element('p',event.event);item.append(element('small','#'+event.task_id+' · '+event.created_at+' UTC'));return item;}):[empty('Chưa có sự kiện.')]));
    $('logs-prev').disabled=state.logOffset===0;$('logs-next').disabled=data.events.length<50;
    $('settings-summary').replaceChildren(element('p','Model: '+(data.settings.provider.configured?data.settings.provider.provider+' / '+data.settings.provider.model:'Chưa cấu hình')),element('p','Worker lease: '+data.settings.runtime.worker_lease_seconds+' giây'),element('p','HTTP body limit: '+data.settings.runtime.max_body_bytes+' bytes'),element('p','Draft generation: '+(data.permissions['draft.generate']?'được phép':'bị tắt')),element('small','Không hiển thị secret hoặc credential hash.'));
    if(document.activeElement!==$('request-limit'))$('request-limit').value=budget.request_limit;
    if(document.activeElement!==$('token-limit'))$('token-limit').value=budget.output_token_limit;
    $('pause-project').textContent=overview.paused?'Tiếp tục dự án':'Tạm dừng dự án';
    $('toggle-generation').textContent=data.permissions['draft.generate']?'Tắt tạo draft':'Bật tạo draft';
    $('updated').textContent='Đã đọc trạng thái lúc '+new Date().toLocaleTimeString('vi-VN');
    $('workspace').dataset.projectId=String(overview.project_id);$('workspace').setAttribute('aria-busy','false');
    applyPermissions();
  }
  async function refresh() {
    const project=state.project,generation=++state.generation;if(!project||!state.token)return;
    const query='?project_id='+project;
    const [overview,tasks,memory,agents,approvals,usage,events,settings,permissions]=await Promise.all([
      api('overview'+query),api('tasks'+query+'&limit='+size+'&offset='+state.taskOffset),api('memory'+query+'&limit='+size+'&offset='+state.memoryOffset),
      api('agent-registry'+query),api('approvals'+query),api('usage'+query),api('events'+query+'&limit=50&offset='+state.logOffset),api('settings'+query),api('permissions'+query)
    ]);
    if(generation!==state.generation||project!==state.project||!state.token)return;
    state.data={overview,tasks,memory,agents,approvals,usage,events,settings,permissions};render();
    if(state.view==='tasks'&&!$('task-detail').hidden)await openTask({id:Number($('task-detail').dataset.taskId),project_id:project},true);
  }
  async function enqueue(task) {
    const acknowledged=task.status!=='blocked'||confirm('Đã kiểm tra lý do blocked và khả năng request trước đã tính phí?');if(!acknowledged)return;
    const response=await fetch('/api/tasks/'+task.id+'/enqueue?project_id='+task.project_id,{method:'POST',headers:{Authorization:'Bearer '+state.token,'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},body:JSON.stringify({acknowledge_ambiguous_cost:task.status==='blocked'})});
    const body=await response.json();if(!response.ok)throw Error(body.detail||'Không enqueue được.');notify('Đã lưu job. Worker cần chạy để xử lý.');await refresh();
    if(state.project===task.project_id)await openTask({...task,status:'queued'});
  }
  async function openTask(task,silent=false) {
    const project=task.project_id, generation=++state.detailGeneration;route('tasks');
    if(!silent)$('task-detail').hidden=true;
    const [currentTask,artifacts,events]=await Promise.all([api(`tasks/${task.id}?project_id=${project}`),api(`tasks/${task.id}/artifacts?project_id=${project}`),api(`tasks/${task.id}/events?project_id=${project}`)]);
    if(state.project!==project||generation!==state.detailGeneration)return;
    task=currentTask;
    const panel=$('task-detail');panel.hidden=false;panel.dataset.taskId=task.id;panel.replaceChildren(element('h2','Nhiệm vụ #'+task.id),chip(task.status),element('p',task.request));
    const actions=element('div',undefined,'actions');
    if(['pending','failed','revision','blocked'].includes(task.status))actions.append(action('Đưa vào hàng đợi',()=>enqueue(task),canWrite()));
    if(!['approved','cancelled','succeeded','executing'].includes(task.status))actions.append(action('Hủy nhiệm vụ',async()=>{await api(`tasks/${task.id}/cancel?project_id=${project}`,{});await refresh();await openTask({...task,status:'cancelled'});},canWrite(),'danger'));
    const current=artifacts[0];
    if(task.status==='review'&&current){actions.append(action('Duyệt đúng phiên bản v'+current.version,async()=>{await api(`tasks/${task.id}/review?project_id=${project}`,{action:'approve',artifact_version_id:current.id});await refresh();await openTask({...task,status:'approved'});},state.me.owner,'primary'),action('Yêu cầu sửa',async()=>{const feedback=prompt('Phản hồi cho bản nháp v'+current.version);if(feedback===null)return;await api(`tasks/${task.id}/review?project_id=${project}`,{action:'revise',feedback,artifact_version_id:current.id});await refresh();await openTask({...task,status:'revision'});},state.me.owner));}
    panel.append(actions);
    if(artifacts.length){const versions=element('div',undefined,'artifact-grid');for(const artifact of artifacts){const box=element('section');box.append(element('h3','Bản nháp v'+artifact.version),element('small',artifact.kind),element('p',artifact.content_hash,'hash'),element('pre',artifact.content));versions.append(box);}panel.append(element('h3','Phiên bản đã lưu'),versions);}else panel.append(empty('Chưa có artifact hoặc kết quả AI.'));
    const timeline=element('div',undefined,'timeline');for(const event of events){const item=element('p',event.event);item.append(element('small',event.created_at+' UTC'));timeline.append(item);}panel.append(element('h3','Timeline'),timeline);
  }
  function submit(id,callback) {$(id).addEventListener('submit',event=>{event.preventDefault();safe(callback,event.submitter);});}
  submit('login-form',async()=>{try{state.token=$('token').value;state.me=await api('me');await loadProjects();await refresh();$('token').value='';$('login-error').hidden=true;$('login').hidden=true;$('workspace').hidden=false;$('role').textContent=state.me.owner?'Owner':state.me.role+' · project scoped';route('overview');}catch(error){state.token='';$('login-error').textContent=error.message;$('login-error').hidden=false;}});
  submit('task-form',async()=>{const project=state.project;const result=await api('manager/tasks',{project_id:project,request:$('request').value});if(result.status!=='resolved'){notify(result.message);return;}if(state.project===project)$('request').value='';state.taskOffset=0;await refresh();notify('Đã tạo nhiệm vụ #'+result.task_id+'. Chưa chạy AI.');route('tasks');});
  submit('project-form',async()=>{const result=await api('projects',{name:$('name').value,description:$('description').value});$('name').value='';$('description').value='';await loadProjects(result.id);$('task-detail').hidden=true;await refresh();notify('Đã tạo project; chưa có dữ liệu hoặc tích hợp bên ngoài.');});
  submit('memory-form',async()=>{const project=state.project;await api('memory',{project_id:project,content:$('memory').value});if(state.project===project)$('memory').value='';state.memoryOffset=0;await refresh();});
  submit('budget-form',async()=>{await api('projects/'+state.project+'/budget',{request_limit:Number($('request-limit').value),output_token_limit:Number($('token-limit').value)},'PUT');await refresh();notify('Đã lưu giới hạn project.');});
  $('pause-project').addEventListener('click',()=>safe(async()=>{await api('projects/'+state.project+'/pause',{paused:!state.data.overview.paused},'PUT');await refresh();},$('pause-project')));
  $('toggle-generation').addEventListener('click',()=>safe(async()=>{await api('projects/'+state.project+'/permissions',{tool:'draft.generate',enabled:!state.data.permissions['draft.generate']},'PUT');await refresh();},$('toggle-generation')));
  $('worker-tick').addEventListener('click',()=>safe(async()=>{const result=await api('worker/run-once?project_id='+state.project,{});await refresh();notify('Worker: '+result.status+(result.reason?' · '+result.reason:''));},$('worker-tick')));
  $('project').addEventListener('change',()=>safe(async()=>{state.project=Number($('project').value);state.taskOffset=state.memoryOffset=state.logOffset=0;resetProjectView();notify('');await refresh();}));
  $('refresh').addEventListener('click',()=>safe(refresh,$('refresh')));
  $('logout').addEventListener('click',()=>{state.token='';state.me=null;state.data=null;state.project=0;state.generation++;$('workspace').hidden=true;$('login').hidden=false;$('token').value='';$('tasks').replaceChildren();$('task-detail').replaceChildren();});
  $('task-filter').addEventListener('change',()=>{if(state.data)render();});
  for(const button of document.querySelectorAll('[data-view]'))button.addEventListener('click',()=>route(button.dataset.view));
  for(const [prefix,key,step] of [['tasks','taskOffset',size],['memory','memoryOffset',size],['logs','logOffset',50]])for(const direction of ['prev','next'])$(prefix+'-'+direction).addEventListener('click',()=>safe(async()=>{state[key]=Math.max(0,state[key]+(direction==='prev'?-step:step));await refresh();}));
  setInterval(()=>{if(state.token&&state.project&&!document.hidden)safe(refresh);},5000);
})();
