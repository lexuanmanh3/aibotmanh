'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const aiModes = $('ai-connection-form').elements.namedItem('mode');
  const aiKeyModes = ['openai_key','gemini_key','vilao_key'];
  const aiMethodNames = Object.fromEntries([...aiModes].map(input=>[input.value,input.labels[0].textContent.trim()]));
  const aiMethodHints = {
    legacy:'Dùng model đã cấu hình trong cửa sổ chạy AIBotManh trên máy này.',
    chatgpt_oauth:'Lưu cấu hình trước khi uỷ quyền. Suy luận qua ChatGPT OAuth hiện chưa khả dụng.',
    vertex_oauth:'Lưu model, Google Cloud Project và vị trí trước khi uỷ quyền.'
  };
  const aiStatusNames = {
    blocked:'Chưa sẵn sàng', disconnected:'Đã tắt kết nối trực tiếp',
    configured_unverified:'Đã lưu cấu hình',
    authorized_unverified:'Đã uỷ quyền',
    refresh_required:'Cần làm mới phiên uỷ quyền',
    authorized_inference_blocked:'Đã uỷ quyền, suy luận chưa khả dụng'
  };
  const state = {token:'', me:null, project:0, projects:[], view:'overview', generation:0, scopeEpoch:0, toolRequest:0, detailGeneration:0, knowledgeGeneration:0, taskOffset:0, memoryOffset:0, logOffset:0, lastChatId:0, data:null};
  const size = 25;
  const pages = {
    overview:['Tổng quan','Nhiệm vụ, worker và ngân sách từ trạng thái đã lưu.'],
    chat:['AI Chat','Hỏi đáp trực tiếp trong ngữ cảnh dự án; đọc Knowledge đã xác nhận và Memory dự án, tính vào ngân sách project.'],
    office:['AI Office','Agent capabilities và các job đang chạy thực tế.'],
    tasks:['Nhiệm vụ','Hàng đợi, version bản nháp, kiểm duyệt và timeline.'],
    projects:['Dự án','Mọi dữ liệu được giới hạn theo quyền truy cập dự án.'],
    memory:['Memory','Ghi nhớ thủ công có phạm vi; chưa tự học hoặc semantic verification.'],
    knowledge:['Knowledge','Nguồn văn bản/version, owner verification và FTS retrieval theo dự án.'],
    skills:['Skills','Chọn một kỹ năng và chạy trên dữ liệu của dự án đang mở.'],
    approvals:['Phê duyệt','Approval gắn artifact/hash/action/destination và thời hạn.'],
    costs:['Ngân sách / Usage','Usage có provenance từ provider hoặc trạng thái unknown.'],
    logs:['Nhật ký','Sự kiện thực của các nhiệm vụ trong dự án.'],
    diagnostics:['Kiểm tra hệ thống','Bộ kiểm tra đọc dữ liệu thật, lưu kết quả và không tự sửa hệ thống.'],
    research:['Research / SEO','Đọc URL công khai được owner cho phép; giữ provenance và trạng thái thiếu nguồn.'],
    coding:['Lập trình / Coding','Coding trên runner riêng, kiểm thử và Draft PR để duyệt.'],
    testing:['Bắt đầu test','Các bước dùng API và dữ liệu thật; trạng thái bên dưới là quan sát, không phải kết quả nghiệm thu tự động.'],
    bridge:['Local Bridge','Đọc Issue đã chỉ định và đưa vào danh sách nhiệm vụ để xem trước.'],
    'ai-connections':['Cấu hình AI','Chọn model và kiểm tra phản hồi cho dự án đang mở.'],
    settings:['Cài đặt','Trạng thái cấu hình, quyền công cụ, pause và giới hạn project.']
  };
  const canWrite = () => state.me && (state.me.owner || state.me.role === 'editor');
  const chatReady = () => state.data?.settings.openclaw.enabled
    ? state.data.settings.openclaw.token_configured : state.data?.settings.provider.configured;
  function element(tag, text, className) { const node=document.createElement(tag); if(text!==undefined)node.textContent=String(text); if(className)node.className=className; return node; }
  function empty(message='Chưa có dữ liệu.') { return element('p',message,'empty'); }
  function chip(status) { const node=element('span',status,'chip '+status); node.dataset.state=status; return node; }
  function notify(message) { $('notice').textContent=message; $('notice').hidden=!message; }
  async function api(path, body, method, extraHeaders) {
    const token=state.token;
    const headers={...(extraHeaders||{}), Authorization:'Bearer '+token};
    const options={method:method || (body===undefined?'GET':'POST'),headers};
    if(body!==undefined){headers['Content-Type']='application/json';options.body=JSON.stringify(body);}
    if(body?.api_key)options.redirect='error';
    const response=await fetch('/api/'+path,options);
    const result=await response.json().catch(()=>({detail:'Phản hồi server không hợp lệ.'}));
    if(response.status===401&&state.token===token&&!$('workspace').hidden){disconnect();$('login-error').textContent='Phiên không còn quyền truy cập. Vui lòng đăng nhập lại.';$('login-error').hidden=false;}
    if(!response.ok){const error=Error(typeof result.detail==='string'?result.detail:'Dữ liệu đầu vào hoặc quyền truy cập không hợp lệ.');error.status=response.status;throw error;}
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
    if(view!=='ai-connections'&&state.view==='ai-connections'){
      $('ai-api-key').value='';
      resetAiCatalog();
    }
    if(view==='ai-connections'&&state.view!==view)notify('');
    state.view=view;
    for(const section of document.querySelectorAll('[data-page]'))section.hidden=section.id!=='view-'+view;
    for(const button of document.querySelectorAll('[data-view]'))button.classList.toggle('active',button.dataset.view===view);
    [$('page-title').textContent,$('page-description').textContent]=pages[view];
    if(view==='coding')safe(loadCoding);
    if(view==='settings'&&state.me?.owner)safe(()=>Promise.all([loadOpenClawRuns(),loadOpenClawAgents(),loadTools()]));
    if(view==='chat'){const box=$('chat-messages');box.scrollTop=box.scrollHeight;if(state.data?.chat?.length)state.lastChatId=state.data.chat[0].id;}
  }
  function stat(label,value,caption='') { const card=element('article',undefined,'panel stat');card.append(element('div',label,'muted'),element('div',value,'value'));if(caption)card.append(element('div',caption,'caption'));return card; }
  function table(headers,rows) {
    if(!rows.length)return empty();
    const node=element('table'),head=element('thead'),tr=element('tr');for(const label of headers)tr.append(element('th',label));head.append(tr);node.append(head);
    const body=element('tbody');for(const row of rows){const r=element('tr');for(const value of row)r.append(element('td',value===null||value===undefined?'Chưa biết':value));body.append(r);}node.append(body);return node;
  }
  function selectedSheets() {
    if($('chat-sheet-context').hidden)return [];
    return [...$('chat-sheet-options').querySelectorAll('input:checked')].map(input=>input.value);
  }
  function sheetLink(source) {
    const link=element('a',source.label+' · '+source.cell_range);
    if(source.url.startsWith('https://docs.google.com/spreadsheets/d/'))link.href=source.url;
    link.target='_blank';link.rel='noopener noreferrer';
    return link;
  }
  function renderSheets(settings) {
    const ready=settings?.credential_configured, sources=settings?.sources||[];
    const selected=new Set(selectedSheets());
    $('sheet-settings').hidden=!settings;
    $('chat-sheet-context').hidden=!ready||!sources.length;
    $('plan-sheet-week').hidden=$('chat-sheet-context').hidden;
    $('sheet-source-form').hidden=Boolean(settings?.unavailable);
    $('sheet-status').textContent=settings?.unavailable
      ? 'Mở lại launcher để dùng phiên bản máy chủ có Google Sheets.'
      : ready
      ? 'Bấm Xem trước để kiểm tra quyền đọc. Chọn tối đa bốn nguồn cho mỗi lượt AI Chat.'
      : 'Chưa có tài khoản Google Sheets chỉ đọc trên máy chủ. Bạn có thể lưu nguồn trước.';
    $('chat-sheet-options').replaceChildren(...sources.map(source=>{
      const label=element('label');
      const box=element('input');box.type='checkbox';box.value=source.id;box.checked=selected.has(source.id);
      box.addEventListener('change',()=>{
        if(selectedSheets().length>4){box.checked=false;notify('Chọn tối đa bốn nguồn Sheets cho mỗi lượt.');}
      });
      label.append(box,document.createTextNode(' '+source.label+' · '+source.cell_range));return label;
    }));
    $('sheet-sources').replaceChildren(...sources.map(source=>{
      const item=element('div',undefined,'actions');item.append(sheetLink(source));
      item.append(action('Xem trước',async()=>{
        const project=state.project,token=state.token, target=$('sheet-preview');
        const request=state.sheetPreviewRequest=(state.sheetPreviewRequest||0)+1;
        const current=()=>project===state.project&&token===state.token&&request===state.sheetPreviewRequest;
        target.textContent='Đang đọc '+source.label+'…';
        try{
          const preview=await api('google-sheets/sources/'+source.id+'/preview?project_id='+project);
          if(!current())return;
          target.replaceChildren(element('p',preview.label+' · '+preview.row_count+' dòng có dữ liệu. Đang hiển thị tối đa 5 dòng.'),
            table(['Dòng','Giá trị các ô'],preview.rows.map(row=>[row.row,row.cells.join(' | ')])));
        }catch(error){if(current()){target.textContent='';throw error;}}
      },ready),action('Gỡ nguồn',async()=>{
        const project=state.project,token=state.token;
        await api('google-sheets/sources/'+source.id+'?project_id='+project,undefined,'DELETE');
        if(project===state.project&&token===state.token){
          state.sheetPreviewRequest=(state.sheetPreviewRequest||0)+1;$('sheet-preview').textContent='';await refresh();
        }
      }));
      return item;
    }));
  }
  function applyPermissions() {
    $('save-coding').disabled=!state.me?.owner||$('save-coding').dataset.busy==='true';
    $('submit-coding').disabled=!state.me?.owner||!state.coding?.enabled||!state.coding?.credential_configured||state.data?.overview.paused||$('submit-coding').dataset.busy==='true';
    for(const id of ['add-task','add-run-task','start-workflow','add-memory','ingest-knowledge','send-chat'])$(id).disabled=!canWrite()||$(id).dataset.busy==='true';
    for(const id of ['add-project','save-budget','pause-project','toggle-generation','worker-tick','run-system-check','save-research','run-research','clear-chat'])$(id).disabled=!state.me?.owner||$(id).dataset.busy==='true';
    if(!state.data?.researchPolicy.enabled)$('run-research').disabled=true;
    if(!state.data||state.data.overview.paused){$('worker-tick').disabled=true;$('add-run-task').disabled=true;$('start-workflow').disabled=true;$('send-chat').disabled=true;}
    const auditButton=$('run-seo-audit');
    auditButton.disabled=!state.me?.owner||!selectedSeoAudit()||state.data.overview.paused||auditButton.dataset.busy==='true';
    if(!chatReady()||!state.data?.permissions['draft.generate'])$('send-chat').disabled=true;
    for(const id of ['save-openclaw','probe-openclaw','refresh-openclaw','refresh-openclaw-agents','save-managed-agent'])$(id).disabled=!state.me?.owner||$(id).dataset.busy==='true';
    const inventoryButton=$('refresh-openclaw-inventory');
    const openclaw=state.data?.settings.openclaw;
    inventoryButton.disabled=!state.me?.owner||!openclaw?.agent_id||!openclaw?.token_configured||inventoryButton.dataset.busy==='true';
    const toolButton=$('run-knowledge-tool-check');
    toolButton.disabled=!state.me?.owner||!state.data?.permissions['knowledge.read']||
      state.data?.overview.paused||!$('knowledge-tool-agent').options.length||toolButton.dataset.busy==='true';
    const mcpReady=state.me?.owner&&state.mcpSettings?.configured&&state.data?.permissions['mcp.read']&&!state.data?.overview.paused;
    const mcpBusy=$('read-mcp-catalog').dataset.busy==='true'||$('check-mcp-tool').dataset.busy==='true';
    $('read-mcp-catalog').disabled=!mcpReady||mcpBusy;
    $('check-mcp-tool').disabled=!mcpReady||mcpBusy||!state.mcpApproved;
    const bridge=state.data?.bridge;
    $('bridge-start').disabled=!state.me?.owner||!bridge||bridge.mode==='running'||$('bridge-start').dataset.busy==='true';
    $('bridge-pause').disabled=!state.me?.owner||bridge?.mode!=='running'||$('bridge-pause').dataset.busy==='true';
    $('bridge-stop').disabled=!state.me?.owner||!bridge||bridge.mode==='stopped'||$('bridge-stop').dataset.busy==='true';
    $('bridge-poll').disabled=!state.me?.owner||bridge?.mode!=='running'||!bridge.credential_configured||
      state.data.overview.paused||$('bridge-poll').dataset.busy==='true';
    const ai=state.data?.settings.ai_connection, mode=aiModes.value;
    for(const id of ['ai-mode','ai-model','ai-cloud-project','ai-location','save-ai-connection','start-ai-oauth','check-ai-connection','disconnect-ai-connection','load-ai-models']){
      $(id).disabled=!state.me?.owner||!ai||$(id).dataset.busy==='true';
    }
    $('ai-model-settings').hidden=mode==='legacy'||mode==='disabled';
    $('ai-model').disabled||=$('ai-model-settings').hidden;
    $('ai-model').required=!$('ai-model-settings').hidden&&mode!=='chatgpt_oauth';
    $('ai-model-label').textContent=mode==='chatgpt_oauth'?'Model ID (không bắt buộc)':'Model ID';
    $('ai-model').placeholder=mode==='vilao_key'?'Ví dụ: claude-opus-5':'';
    $('ai-method-hint').textContent=aiMethodHints[mode]||'';
    $('ai-method-hint').hidden=!aiMethodHints[mode];
    const keyVisible=state.me?.owner&&aiKeyModes.includes(mode);
    const keySaved=ai?.saved_key_modes?.includes(mode);
    const localKeyTransport=state.data?.settings.runtime.run_mode==='local-test'&&
      ['127.0.0.1','localhost','[::1]'].includes(location.hostname);
    const keyTransport=location.protocol==='https:'||localKeyTransport;
    $('ai-key-settings').hidden=!keyVisible;
    $('ai-api-key').disabled=!keyVisible||!ai?.dashboard_key_available||!keyTransport;
    $('ai-key-status').textContent=!keyTransport?'Mở qua HTTPS hoặc dùng dashboard local từ launcher.':!ai?.dashboard_key_available?
      'Kho khóa dashboard chưa sẵn sàng. Trên Mac, hãy khởi động lại bằng start-test.command.':keySaved?
      'Đã lưu khóa cho dự án. Để trống nếu giữ khóa hiện tại.':
      'Khóa dành riêng cho dự án này. Để trống nếu dùng khóa từ môi trường server.';
    $('ai-vertex-settings').hidden=mode!=='vertex_oauth';
    const draft=aiDraft();
    const dirty=Boolean(ai&&Object.keys(draft).some(key=>draft[key]!==ai[key]));
    const gateway=state.data?.settings.openclaw.enabled;
    const currentServer=Number.isInteger(ai?.revision);
    $('load-ai-models').hidden=!keyVisible;
    $('load-ai-models').disabled||=!currentServer;
    $('ai-model-picker').disabled=!state.me?.owner||$('load-ai-models').disabled;
    $('start-ai-oauth').hidden=!state.me?.owner||!['chatgpt_oauth','vertex_oauth'].includes(mode);
    $('ai-oauth-actions').hidden=$('start-ai-oauth').hidden;
    $('start-ai-oauth').disabled||=dirty;
    $('check-ai-connection').hidden=!state.me?.owner||gateway;
    $('check-ai-connection').disabled||=!currentServer||!ai?.configured||dirty||gateway||
      state.data?.overview.paused||!state.data?.permissions['draft.generate'];
    $('go-ai-chat').hidden=!chatReady();
    $('go-openclaw-settings').hidden=!state.me?.owner||!ai;
    if(ai){
      const checked=Boolean(currentServer&&state.aiCheck&&
        state.aiCheck.revision===ai.revision&&state.aiCheck.model===ai.resolved_model);
      $('ai-connection-status').dataset.state=ai.status;
      $('ai-connection-status').textContent=gateway?'OpenClaw Gateway đang xử lý AI Chat':
        (checked&&state.aiCheck.state==='verified'?'Đã nhận phản hồi thử trong phiên này':aiStatusNames[ai.status]||'Chưa sẵn sàng');
      const projectModel=gateway?state.data.settings.openclaw.model:(ai.resolved_model||ai.model);
      $('ai-saved-model').textContent=[gateway?'OpenClaw':aiMethodNames[ai.mode],projectModel].filter(Boolean).join(' · ');
      $('ai-check-hint').textContent=!currentServer?'Mở lại launcher để dùng chức năng tải và thử model.':
        gateway?'Mở thiết lập OpenClaw để kiểm tra kết nối hiện tại.':
        dirty?'Lưu thay đổi trước khi chạy thử cấu hình này.':
        !ai.configured?aiReason(ai.reason):
        state.data.overview.paused?'Dự án đang tạm dừng.':
        !state.data.permissions['draft.generate']?'Dự án đang tắt quyền tạo nội dung AI.':
        'Gửi một câu thử ngắn và tính vào ngân sách dự án.';
      renderAiCheck(checked&&!gateway?state.aiCheck:null);
    }
  }
  function aiDraft() {
    const mode=aiModes.value;
    const draft={mode,model:mode==='legacy'||mode==='disabled'?'':$('ai-model').value.trim(),
      cloud_project:mode==='vertex_oauth'?$('ai-cloud-project').value.trim():'',
      location:mode==='vertex_oauth'?$('ai-location').value.trim():''};
    if(!$('ai-api-key').disabled&&$('ai-api-key').value.trim())draft.api_key=$('ai-api-key').value.trim();
    return draft;
  }
  function aiReason(message='') {
    return ({
      'Configure LLM_MODEL (or OPENAI_MODEL for openai)':'Chưa có Model ID trong launcher.',
      'BLOCKED: provider API key is not configured':'Nhập API key hoặc kiểm tra khóa trong môi trường server.',
      'AI disconnected for this project':'Chọn và lưu một nhà cung cấp để dùng AI Chat.',
      'Project budget exhausted; no model request sent':'Dự án đã hết ngân sách lượt hoặc token.'
    })[message]||(message.startsWith('BLOCKED: ChatGPT plan inference')?
      'Suy luận qua gói ChatGPT chưa hỗ trợ giới hạn đầu ra của dự án.':message.replace(/^BLOCKED: /,''));
  }
  function resetAiCatalog(message='') {
    state.aiCatalogEpoch=(state.aiCatalogEpoch||0)+1;
    $('ai-catalog').hidden=true;
    $('ai-model-picker').replaceChildren();
    $('ai-catalog-status').hidden=!message;
    $('ai-catalog-status').textContent=message;
  }
  function renderAiCheck(check) {
    $('ai-check-result').hidden=!check;
    $('ai-check-result').dataset.state=check?.state||'';
    $('ai-check-message').textContent=check?.message||'';
    $('ai-check-preview').textContent=check?.preview||'';
    $('ai-check-preview').hidden=!check?.preview;
  }
  function clearOAuthLink() {
    $('open-ai-oauth').hidden=true;
    $('open-ai-oauth').removeAttribute('href');
    $('open-ai-oauth').textContent='';
  }
  function reportRevocation(result) {
    if(result.upstream_revocation==='not_confirmed')notify('Đã ngắt dự án. Chưa xác nhận thu hồi quyền tại OpenAI.');
    if(result.upstream_revocation==='local_only')notify('Đã ngắt dự án. Quyền tại Google được quản lý trong tài khoản Google.');
  }
  function renderOpenClawSettings(config) {
    $('openclaw-admin').hidden=!state.me?.owner;
    if(!state.me?.owner)return;
    $('openclaw-status').textContent=(config.enabled?'Đang bật cho dự án. ':'Đang tắt cho dự án. ')+
      (config.token_configured?'API đã nhận token cho URL này.':'API chưa nhận token cho URL này.');
    const form=$('openclaw-form'),revision=config.revision||'default';
    if(form.dataset.revision===revision)return;
    $('openclaw-inventory').replaceChildren();
    $('openclaw-inventory-status').textContent=!config.agent_id?'Chưa gán agent cho dự án.':
      !config.token_configured?'Gateway chưa có token phù hợp.':'Chưa tải danh mục cho cấu hình hiện tại.';
    $('openclaw-url').value=config.gateway_url;
    $('openclaw-agent').value=config.agent_id;
    $('openclaw-model').value=config.model;
    $('openclaw-cap').value=config.max_tokens;
    $('openclaw-enabled').checked=config.enabled;
    $('openclaw-attest').checked=config.enabled;
    form.dataset.revision=revision;
  }
  async function loadOpenClawInventory() {
    const scope=state.scopeEpoch, token=state.token, revision=state.data.settings.openclaw.revision;
    const current=()=>state.scopeEpoch===scope&&state.token===token&&state.data?.settings.openclaw.revision===revision;
    const status=$('openclaw-inventory-status'), inventory=$('openclaw-inventory');
    status.textContent='Đang đọc danh mục Gateway…';
    inventory.replaceChildren();
    let result;
    try{result=await api('openclaw/inventory?project_id='+state.project);}
    catch(error){if(current()){status.textContent='Chưa đọc được danh mục Gateway.';throw error;}return;}
    if(!current())return;
    status.textContent='Agent '+result.agent_id+' · Gateway '+(result.gateway_version||'chưa rõ phiên bản')+' · Chỉ đọc danh mục';
    for(const [label,catalog] of [['Tools lõi',result.tools],['Skills trong workspace của agent',result.skills]]){
      inventory.append(element('h4',label));
      if(catalog.status==='unsupported'){inventory.append(empty('Phiên bản Gateway không cung cấp danh mục này.'));continue;}
      if(!catalog.items.length){inventory.append(empty('Gateway không trả mục nào trong phạm vi này.'));continue;}
      const list=element('ul');
      for(const item of catalog.items){
        const visibility=item.model_visible===true?' · Gateway hiển thị cho model':
          item.model_visible===false?' · Gateway ẩn khỏi model':'';
        list.append(element('li',item.id+visibility));
      }
      inventory.append(list);
      if(catalog.limited)inventory.append(element('p','Một số mục vượt giới hạn hoặc không thể hiển thị.','muted'));
    }
  }
  async function loadTools() {
    const scope=state.scopeEpoch, request=++state.toolRequest, token=state.token, project=state.project;
    const current=()=>scope===state.scopeEpoch&&request===state.toolRequest&&token===state.token;
    const panel=$('tools-admin');
    panel.dataset.project=project;
    panel.dataset.permissions=JSON.stringify(state.data?.permissions||{});
    const status=$('tools-status');
    status.textContent='Đang tải quyền công cụ…';
    let catalog;
    try{catalog=await api('tools?project_id='+project);}
    catch(error){if(current()){delete panel.dataset.project;status.textContent='Chưa đọc được danh mục công cụ.';throw error;}return;}
    if(!current())return;
    panel.dataset.permissions=JSON.stringify(Object.fromEntries(catalog.map(tool=>[tool.id,tool.permission_enabled])));
    const cards=catalog.map(tool=>{
      const card=element('article',undefined,'task-card');
      card.dataset.toolId=tool.id;
      card.append(element('h3',tool.name),element('p',tool.category+' · '+tool.impact),
        element('p',tool.implemented?(tool.permission_enabled?'Được phép trong dự án':'Quyền đang tắt'):'Chưa triển khai'));
      if(tool.check?.contract){
        const details=element('details');
        details.append(element('summary','Schema và phiên bản công cụ'),
          element('p','Phiên bản '+tool.check.contract.version+' · SHA-256 '+tool.check.contract.sha256,'muted'),
          element('pre',JSON.stringify({input:tool.check.contract.input_schema,output:tool.check.contract.output_schema},null,2)));
        card.append(details);
      }
      if(tool.implemented)card.append(action(tool.permission_enabled?'Tắt quyền':'Bật quyền',async()=>{
        await api('projects/'+project+'/permissions',{tool:tool.id,enabled:!tool.permission_enabled},'PUT');
        if(current())await Promise.all([refresh(),loadTools()]);
      }));
      return card;
    });
    $('tools-catalog').replaceChildren(...cards);
    const knowledge=catalog.find(tool=>tool.id==='knowledge.read');
    const agent=$('knowledge-tool-agent');
    const previous=agent.value;
    agent.replaceChildren(...knowledge.agent_ids.map(id=>{
      const option=element('option',state.data?.agents.find(item=>item.id===id)?.label||id);
      option.value=id;
      return option;
    }));
    if(knowledge.agent_ids.includes(previous))agent.value=previous;
    const last=knowledge.check.last_result;
    $('knowledge-tool-result').textContent=last?'Lần kiểm gần nhất tìm thấy '+last.match_count+' tài liệu đã xác nhận.':'Chưa chạy kiểm tra Knowledge.';
    status.textContent='Quyền công cụ trong dự án hiện tại.';
    applyPermissions();
    await loadMcpSettings(project, current);
  }
  async function loadMcpSettings(project,current) {
    let settings;
    try{settings=await api('mcp/settings?project_id='+project);}
    catch(error){if(current()){
      state.mcpSettings=null;state.mcpApproved=false;applyPermissions();
      $('mcp-status').textContent=error.message;
    }return;}
    if(!current())return;
    state.mcpSettings=settings;
    state.mcpApproved=false;
    $('mcp-catalog').replaceChildren();
    $('mcp-output').textContent='';$('mcp-output').hidden=true;
    $('mcp-status').textContent=!settings.configured?'Chưa cấu hình MCP server local cho dự án.':
      !settings.permission_enabled?'Đã cấu hình server. Bật quyền “Đọc công cụ qua MCP” để kiểm tra.':
      settings.paused?'Dự án đang tạm dừng.':'Đã lưu cấu hình server. Đọc danh mục để kiểm tra kết nối.';
    applyPermissions();
  }
  async function useMcp(operation) {
    const scope=state.scopeEpoch, request=state.toolRequest, token=state.token, project=state.project;
    const current=()=>scope===state.scopeEpoch&&request===state.toolRequest&&token===state.token;
    const status=$('mcp-status'), output=$('mcp-output'), catalog=$('mcp-catalog');
    state.mcpApproved=false;
    applyPermissions();
    status.textContent=operation==='catalog'?'Đang đọc danh mục MCP…':'Đang chạy thử tool MCP đã duyệt…';
    output.textContent='';output.hidden=true;
    if(operation==='catalog')catalog.replaceChildren();
    let result;
    try{result=await api('mcp/'+operation+'?project_id='+project,{});}
    catch(error){if(current())status.textContent=error.message;return;}
    if(!current())return;
    if(operation==='catalog'){
      state.mcpApproved=result.approved_tool_available;
      status.textContent='Đã kết nối MCP '+result.protocol+(result.limited?' · Danh mục vượt phạm vi trang đầu.':'');
      catalog.replaceChildren(table(['Tool','Chỉ đọc theo server','SHA-256 của schema'],result.tools.map(tool=>[
        tool.name,tool.server_read_only_hint?'Có':'Chưa xác nhận',tool.schema_sha256,
      ])));
    }else{
      status.textContent='Đã nhận kết quả tool '+result.tool+'.';
      output.textContent=result.text;output.hidden=false;
      state.mcpApproved=true;
    }
    applyPermissions();
  }
  function editOpenClawAgent(agent=null) {
    state.managedAgentEdit=agent;
    state.managedAgentCreate=null;
    $('openclaw-agent-form').reset();
    $('managed-agent-name').value=agent?.name||'';
    $('managed-agent-model').value=agent?.model||'';
    $('cancel-agent-edit').hidden=!agent;
    $('save-managed-agent').textContent=agent?'Lưu thay đổi':'Tạo agent';
  }
  async function loadOpenClawAgents() {
    const project=state.project,token=state.token;
    if(!project||!state.me?.owner)return;
    const request=state.managedAgentRequest=(state.managedAgentRequest||0)+1;
    const query='?project_id='+project,base='openclaw/managed-agents';
    const current=()=>project===state.project&&token===state.token;
    const result=await api(base+query);
    if(!current()||request!==state.managedAgentRequest)return;
    const config=state.data?.settings.openclaw;
    $('openclaw-agent-form').hidden=!result.admin_enabled;
    $('openclaw-agents-status').textContent=result.admin_enabled?
      'Agent mới dùng Gateway đã lưu trong cấu hình dự án.':'Để tạo, sửa hoặc xóa agent, đặt OPENCLAW_AGENT_ADMIN_ENABLED=1 trên server.';
    const statuses={ready:'Gateway đã xác nhận',pending:'Đang chờ Gateway',unknown:'Cần đối chiếu Gateway'};
    $('openclaw-agents').replaceChildren(...(result.agents.length?result.agents.map(agent=>{
      const card=element('article',undefined,'task-card');
      card.dataset.agentId=agent.id;
      card.append(element('strong',agent.name),element('p',agent.id+' · '+agent.model+' · '+agent.gateway_url),
        element('p',statuses[agent.status]+(agent.bound?' · Đang cấp cho Chat và bản nháp':'')));
      const buttons=element('div',undefined,'actions');
      const path=base+'/'+agent.id;
      const receipt=element('p',undefined,'muted');receipt.setAttribute('role','status');
      if(agent.status==='ready')buttons.append(action('Kiểm tra agent trên Gateway',async()=>{
        const checked=await api(path+query);
        if(current())receipt.textContent={
          matched:'Tên và model khớp trên Gateway.',absent:'Gateway chưa trả về ID agent này.',
          different:'Tên hoặc model trên Gateway khác cấu hình đã lưu.'
        }[checked.observed];
      }));
      if(agent.status==='ready'&&config?.gateway_url===agent.gateway_url){
        buttons.append(action('Điền vào cấu hình',()=>{
          $('openclaw-agent').value=agent.id;$('openclaw-model').value=agent.model;
          $('openclaw-attest').checked=false;$('openclaw-attest').focus();
        }));
      }
      if(result.admin_enabled&&agent.status==='ready'&&!agent.bound){
        buttons.append(action('Sửa agent',()=>{editOpenClawAgent(agent);$('managed-agent-name').focus();}));
        if(!agent.has_history)buttons.append(action('Xóa agent',async()=>{
          if(!confirm('Xóa '+agent.name+' khỏi Gateway? Gateway sẽ dọn mục phiên của agent.'))return;
          try{await api(path+query,{revision:agent.revision,confirm_agent_id:agent.id},'DELETE');}
          catch(error){if(current())await loadOpenClawAgents().catch(()=>{});throw error;}
          if(current())await loadOpenClawAgents();
        }));
      }
      if(agent.status==='ready'&&agent.has_history)card.append(element('small','Lịch sử dự án bảo vệ agent khỏi thao tác xóa.'));
      if(agent.can_reconcile)buttons.append(action('Đối chiếu Gateway',async()=>{
        const checked=await api(path+'/reconcile'+query,{});
        if(!current())return;
        const message=checked.observed?'Gateway chưa xác nhận trạng thái yêu cầu. Kiểm tra trực tiếp Gateway.':
          checked.status==='removed'?'Gateway hiện không liệt kê agent. Hãy kiểm tra việc dọn phiên trên Gateway.':'Tên và model khớp trên Gateway.';
        notify(message);
        await loadOpenClawAgents();
      }));
      card.append(buttons,receipt);
      return card;
    }):[empty('Dự án chưa có agent do AIBotManh quản lý.')]));
  }
  async function loadOpenClawRuns() {
    const project=state.project,token=state.token;
    if(!project||!state.me?.owner)return;
    const query='?project_id='+project;
    const runs=await api('openclaw/sessions'+query);
    if(project!==state.project||token!==state.token)return;
    $('openclaw-runs').replaceChildren(...(runs.length?runs.map(run=>{
      const row=element('article',undefined,'task-card');
      row.append(element('p',(run.task_id?'Nhiệm vụ #'+run.task_id:'AI Chat')+' · '+new Date(run.created_at*1000).toLocaleString('vi-VN')),
        chip(run.status));
      const receipt=element('p',undefined,'muted');
      const path='openclaw/sessions/'+run.id;
      if(!run.task_id&&['preparing','dispatched','unknown','cancel_requested'].includes(run.status)){
        row.append(action('Hủy lượt chat',async()=>{
          const result=await api(path+'/cancel'+query,{},'POST');
          if(project!==state.project||token!==state.token)return;
          notify(result.gateway_aborted?'Gateway đã xác nhận hủy.':'Đã chặn kết quả mới trong AIBotManh. Gateway chưa xác nhận hủy.');
          await loadOpenClawRuns();
        }));
      }
      if(['succeeded','unknown','dispatched','cancel_requested','reconciled'].includes(run.status)){
        row.append(action('Đối soát usage',async()=>{
          const result=await api(path+'/reconcile'+query,{},'POST');
          if(project!==state.project||token!==state.token)return;
          receipt.textContent=result.usage?.completion_tokens===undefined?'Gateway chưa có số output token.':
            'Output token từ Gateway: '+result.usage.completion_tokens;
        }),receipt);
      }
      return row;
    }):[empty('Dự án chưa có lượt OpenClaw.')]));
  }
  function resetProjectView() {
    state.coding=null;state.codingKey=null;state.codingPending=null;
    $('coding-runs').replaceChildren();$('coding-status').textContent='';$('coding-instruction').value='';$('coding-paths').value='';$('coding-enabled').checked=false;delete $('coding-settings-form').dataset.project;
    state.data=null;state.generation++;state.scopeEpoch++;state.detailGeneration++;state.knowledgeGeneration++;state.lastChatId=0;
    $('workspace').setAttribute('aria-busy','true');$('workspace').dataset.projectId='';
    $('task-detail').hidden=true;$('task-detail').replaceChildren();
    $('knowledge-detail').hidden=true;$('knowledge-detail').replaceChildren();$('knowledge-results').replaceChildren();
    $('research-hosts').value='';$('research-attestation').value='';$('research-urls').value='';$('research-enabled').checked=false;delete $('research-settings-form').dataset.project;
    $('chat-status').textContent='';$('chat-input').value='';
    state.sheetPreviewRequest=(state.sheetPreviewRequest||0)+1;
    $('sheet-source-form').reset();$('sheet-preview').textContent='';$('sheet-settings').open=false;
    $('chat-sheet-options').replaceChildren();renderSheets(null);
    state.openclawChatKey=null;
    $('openclaw-admin').hidden=true;
    $('tools-admin').hidden=true;
    delete $('tools-admin').dataset.project;
    delete $('tools-admin').dataset.permissions;
    $('tools-status').textContent='';$('tools-catalog').replaceChildren();
    $('knowledge-tool-check').reset();$('knowledge-tool-agent').replaceChildren();
    $('knowledge-tool-result').textContent='';
    state.mcpSettings=null;state.mcpApproved=false;
    $('mcp-status').textContent='';$('mcp-catalog').replaceChildren();
    $('mcp-output').textContent='';$('mcp-output').hidden=true;
    $('openclaw-token').value='';$('openclaw-probe-result').textContent='';
    $('openclaw-runs').replaceChildren();
    $('openclaw-inventory').replaceChildren();
    $('openclaw-inventory-status').textContent='';
    state.managedAgentRequest=(state.managedAgentRequest||0)+1;
    $('openclaw-agents').replaceChildren();
    $('openclaw-agents-status').textContent='';
    $('openclaw-agent-form').hidden=true;
    editOpenClawAgent();
    delete $('openclaw-form').dataset.revision;
    state.workflowSubmission=null;
    state.seoAuditSubmission=null;
    $('seo-audit-skill').replaceChildren();
    $('seo-skill-candidates').replaceChildren();
    $('bridge-status').textContent='';$('bridge-receipts').replaceChildren();
    clearOAuthLink();$('ai-connection-status').textContent='';delete $('ai-connection-status').dataset.state;
    aiModes.value='legacy';
    $('ai-api-key').value='';
    $('ai-saved-model').textContent='';$('ai-check-hint').textContent='';
    state.aiCheck=null;state.aiRequestKey=null;renderAiCheck(null);resetAiCatalog();
    for(const id of ['ai-model','ai-cloud-project','ai-location'])$(id).value='';
    delete $('ai-connection-form').dataset.project;applyPermissions();
    for(const id of ['stats','attention','tasks','mem','agent-cards','approvals','budget-stats','usage','logs','settings-summary','capability-summary','knowledge-list','system-check-reports','research-reports','testing-status','chat-messages'])$(id).replaceChildren(empty('Đang tải dự án…'));
    $('local-test-banner').hidden=true;
    $('updated').textContent='Đang tải dữ liệu dự án…';
  }
  function disconnect() {
    state.token='';state.me=null;state.project=0;state.projects=[];resetProjectView();
    notify('');$('error').hidden=true;$('error').textContent='';
    for(const id of ['task-filter','request','memory','knowledge-title','knowledge-source','knowledge-url','knowledge-content','knowledge-query','chat-input'])$(id).value='';
    $('project').replaceChildren();$('workspace').hidden=true;$('login').hidden=false;$('token').value='';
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
    $('local-test-banner').hidden=data.settings.runtime.run_mode!=='local-test';
    const sourceCount=data.researchRuns.reduce((sum,run)=>sum+(run.report.pages||[]).length,0);
    $('testing-status').replaceChildren(table(['Hạng mục','Quan sát hiện tại'],[
      ['Workspace',data.settings.runtime.run_mode==='local-test'?'Bản test local · DB riêng':'Workspace hiện tại'],
      ['AI',data.settings.provider.configured?'Đã nhập cấu hình; chưa xác minh suy luận thật':'Chưa cấu hình model/key; vẫn thử được Research, Knowledge, diagnostics'],
      ['Nguồn public',data.researchPolicy.status+(data.researchPolicy.hosts.length?' · '+data.researchPolicy.hosts.join(', '):'')],
      ['Bằng chứng crawl',sourceCount+' trang trong tối đa 5 run mới nhất'],
      ['Knowledge',data.permissions['knowledge.read']?data.knowledge.filter(item=>item.status==='confirmed').length+' confirmed trong trang đang tải':'Đang bị tắt bởi policy'],
      ['System Auditor',data.systemReports[0]?.status||'Chưa có báo cáo'],
      ['AI task',(counts.review||0)+' review · '+(counts.approved||0)+' approved']
    ]));
    $('stats').replaceChildren(stat('Tổng nhiệm vụ',Object.values(counts).reduce((a,b)=>a+b,0)),stat('Worker đang chạy',overview.active_runs,'Lease còn hiệu lực'),stat('Chờ kiểm duyệt',counts.review||0),stat('Bị chặn',(counts.blocked||0)+(counts.failed||0)));
    $('pause-notice').hidden=!overview.paused;
    $('capability-summary').replaceChildren(element('p',data.settings.provider.configured?'Model đã cấu hình: '+data.settings.provider.model:'Model chưa được cấu hình.',data.settings.provider.configured?'':'muted'),element('p','Public crawl: '+data.researchPolicy.status+'. Analytics và publishing chưa sẵn sàng.','muted'));
    const attention=data.tasks.filter(task=>['blocked','failed','review'].includes(task.status));
    $('attention').replaceChildren(...(attention.length?attention.map(taskCard):[empty('Không có mục cần xử lý trong trang hiện tại.')]));
    const filtered=data.tasks.filter(task=>!$('task-filter').value||task.status===$('task-filter').value);
    $('tasks').replaceChildren(...(filtered.length?filtered.map(taskCard):[empty('Không có nhiệm vụ phù hợp trong trang hiện tại.')]));
    $('tasks-prev').disabled=state.taskOffset===0;$('tasks-next').disabled=data.tasks.length<size;
    $('mem').replaceChildren(...(data.memory.length?data.memory.map(memory=>{const node=element('article',undefined,'task-card');node.append(element('p',memory.content),element('small','#'+memory.id+' · manual / legacy · '+memory.created_at));return node;}):[empty('Dự án chưa có Memory.')]));
    $('memory-prev').disabled=state.memoryOffset===0;$('memory-next').disabled=data.memory.length<size;
    $('agent-cards').replaceChildren(...data.agents.map(agent=>{const card=element('article',undefined,'panel agent'),heading=element('div',undefined,'row');card.dataset.agentId=agent.id;heading.append(element('h2',agent.label),chip(agent.state));card.append(heading,element('small','Version '+agent.version+' · '+(agent.workflow_mode||agent.execution_mode)));if(!agent.available)card.append(element('p','Chưa sẵn sàng','muted'));card.append(element('p',agent.capability_note,'muted'));for(const run of agent.active_runs){card.append(element('p','#'+run.task_id+' · '+run.request),action('Xem nhiệm vụ',()=>openTask({id:run.task_id,project_id:overview.project_id})));}return card;}));
    $('project-list').replaceChildren(...state.projects.map(project=>{const card=element('article',undefined,'task-card');card.append(element('h3',project.name),element('p',project.description||'Chưa có mô tả.','muted'));return card;}));
    const knowledgeSnapshot=JSON.stringify(data.knowledge.map(item=>[item.id,item.current_version,item.status,item.expires_at]));
    if(state.knowledgeSnapshot!==knowledgeSnapshot){$('knowledge-results').replaceChildren();state.knowledgeSnapshot=knowledgeSnapshot;}
    $('knowledge-list').replaceChildren(...(data.knowledge.length?data.knowledge.map(item=>{const card=element('article',undefined,'task-card');card.dataset.knowledgeId=item.id;card.append(element('h3',item.title),chip(item.status),element('p',item.kind+' · '+(item.expires_at?'Hết hạn '+new Date(item.expires_at*1000).toLocaleString('vi-VN'):'Chưa đặt hạn')) ,action('Nguồn / versions / kiểm duyệt',()=>openKnowledge(item.id)));return card;}):[empty(data.permissions['knowledge.read']?'Chưa có tài liệu Knowledge.':'Knowledge read đang bị tắt bởi policy.')]));
    $('approvals').replaceChildren(...(data.approvals.length?data.approvals.map(approval=>{const card=element('article',undefined,'task-card');card.append(chip(approval.status),element('p','#'+approval.task_id+' · '+approval.action+' → '+approval.destination),element('p','Artifact: '+approval.artifact_version_id,'hash'),element('p','SHA256: '+approval.content_hash,'hash'),element('small','Hết hạn: '+new Date(approval.expires_at*1000).toLocaleString('vi-VN')));if(approval.status==='approved')card.append(action('Thu hồi',async()=>{await api('approvals/'+approval.id+'?project_id='+overview.project_id,undefined,'DELETE');await refresh();},state.me.owner));return card;}):[empty('Chưa có approval được cấp.')]));
    $('budget-stats').replaceChildren(stat('Request đã dùng / giữ chỗ',budget.requests),stat('Output tokens / upper bound',budget.output_tokens),stat('Usage chưa biết',budget.unknown_runs),stat('Chi phí tiền tệ','Chưa tính','Chưa có bảng giá xác minh'));
    $('usage').replaceChildren(table(['Nguồn','Trạng thái','Input token','Output token','Giữ chỗ tối đa','Model'],
      data.usage.map(row=>[row.task_id?'#'+row.task_id:row.source==='model_test'?'Thử model':'Chat',
        row.state,row.actual_input_tokens,row.actual_output_tokens,row.max_output_tokens,row.model])));
    const chatBox=$('chat-messages');
    $('chat-status').textContent=!canWrite()?'Quyền chỉ đọc (reader): bạn có thể xem lịch sử hội thoại.':overview.paused?'Dự án đang tạm dừng.':!data.permissions['draft.generate']?'Quyền tạo nội dung AI đang bị tắt trong Cài đặt.':data.settings.openclaw.enabled?(chatReady()?'OpenClaw Gateway · Chat và bản nháp theo dự án.':'OpenClaw đang bật. API chưa có URL/token Gateway phù hợp.'):!chatReady()?'Chưa cấu hình model/API key AI trong launcher.':'Model: '+data.settings.provider.provider+' / '+data.settings.provider.model;
    const orderedChat=[...data.chat].reverse();
    chatBox.replaceChildren(...(orderedChat.length?orderedChat.map(item=>{
      const msg=element('article',undefined,'chat-msg '+item.role);msg.dataset.chatId=item.id;
      const label=item.role==='user'?'Bạn':'AIBotManh'+(item.model?' · '+item.model:'');
      msg.append(element('small',label+' · '+new Date(item.created_at*1000).toLocaleTimeString('vi-VN')),element('div',item.content,'chat-body'));
      if(item.google_sheets?.length){
        const links=element('ul');
        for(const source of item.google_sheets){
          const sourceItem=element('li');
          const time=new Date(source.read_at*1000).toLocaleString('vi-VN');
          sourceItem.append(sheetLink(source),document.createTextNode(' · '+source.row_count+' dòng · '+time));links.append(sourceItem);
        }
        msg.append(element('small','Các vùng Google Sheets đã đọc'),links);
      }
      return msg;
    }):[empty('Chưa có hội thoại nào trong dự án này. Hãy nhập câu hỏi bên dưới.')]));
    renderSheets(data.sheets);
    const latestChatId=orderedChat.length?orderedChat[orderedChat.length-1].id:0;
    if(state.view==='chat'&&latestChatId!==state.lastChatId){state.lastChatId=latestChatId;chatBox.scrollTop=chatBox.scrollHeight;}
    $('logs').replaceChildren(...(data.events.length?data.events.map(event=>{const item=element('p',event.event);item.append(element('small','#'+event.task_id+' · '+event.created_at+' UTC'));return item;}):[empty('Chưa có sự kiện.')]));
    $('logs-prev').disabled=state.logOffset===0;$('logs-next').disabled=data.events.length<50;
    $('research-status').textContent='Public crawl: '+data.researchPolicy.status+' · 40 HTTP attempts/giờ/project · 1 run mỗi 30 giây.';
    if($('research-settings-form').dataset.project!==String(overview.project_id)){
      $('research-hosts').value=data.researchPolicy.hosts.join(', ');$('research-enabled').checked=data.researchPolicy.enabled;$('research-settings-form').dataset.project=String(overview.project_id);
    }
    $('research-reports').replaceChildren(...(data.researchRuns.length?data.researchRuns.map(item=>{
      const card=element('article',undefined,'task-card');card.dataset.researchId=item.id;card.append(chip(item.status),element('p',new Date(item.started_at*1000).toLocaleString('vi-VN')));
      for(const page of item.report.pages||[]){card.append(element('h3',page.title||'Không có title'),element('p',page.url),element('small',page.source_status+' · '+page.verification),element('p','HTTP '+page.http_status+' · '+page.bytes+' bytes · '+new Date(page.fetched_at*1000).toLocaleString('vi-VN')),element('p',page.body_sha256,'hash'),element('p',page.description||'Chưa có meta description'),element('pre',page.excerpt));}
      for(const error of item.report.errors||[])card.append(element('p',error.url+' · '+error.code,'error'));
      if(item.report.reason)card.append(element('p',item.report.reason,'error'));
      for(const text of item.report.limitations||[])card.append(element('small',text));return card;
    }):[empty('Chưa có run; chưa thu thập nguồn web.')]));
    $('system-check-reports').replaceChildren(...(data.systemReports.length?data.systemReports.map(item=>{
      const card=element('article',undefined,'task-card');card.dataset.checkId=item.id;
      card.append(element('h3',new Date(item.created_at*1000).toLocaleString('vi-VN')),chip(item.status));
      card.append(table(['Kiểm tra','Trạng thái','Số mục'],(item.report.checks||[]).map(check=>[check.code,check.status,check.count])));
      if(item.report.coverage)card.append(element('p',item.report.coverage.complete?'Đã hoàn tất các kiểm tra trong phạm vi khai báo.':'Phạm vi kiểm tra chưa đầy đủ; xem giới hạn.', 'muted'));
      for(const text of item.report.limitations||[])card.append(element('small',text));
      return card;
    }):[empty('Chưa có báo cáo kiểm tra cho dự án này.')]));
    const bridge=data.bridge;
    $('bridge-status').textContent=bridge?
      ({running:'Đang nhận Issue',paused:'Tạm dừng nhận Issue',stopped:'Đã dừng'}[bridge.mode]+' · '+(bridge.credential_configured?'Đã cấu hình quyền đọc GitHub':'Chưa cấu hình quyền đọc GitHub')):
      'Chỉ owner có quyền nhận Issue và xem lịch sử.';
    $('bridge-receipts').replaceChildren(...(bridge?.receipts.length?bridge.receipts.map(receipt=>{
      const card=element('article',undefined,'task-card'), link=element('a','Issue #'+receipt.issue_number);
      link.href=receipt.issue_url;link.target='_blank';link.rel='noopener noreferrer';
      card.append(link,chip(receipt.status),action('Nhiệm vụ #'+receipt.task_id,()=>openTask({id:receipt.task_id,project_id:overview.project_id})));
      return card;
    }):[empty('Chưa có Issue đã nhập.')]));
    const ai=data.settings.ai_connection;
    if($('ai-connection-form').dataset.project!==String(overview.project_id)){
      aiModes.value=ai.mode;$('ai-model').value=ai.model;$('ai-cloud-project').value=ai.cloud_project;
      $('ai-location').value=ai.location;$('ai-connection-form').dataset.project=String(overview.project_id);
    }
    $('settings-summary').replaceChildren(element('p','Model: '+(data.settings.provider.configured?data.settings.provider.provider+' / '+data.settings.provider.model:'Chưa cấu hình')),element('p','Worker lease: '+data.settings.runtime.worker_lease_seconds+' giây'),element('p','HTTP body limit: '+data.settings.runtime.max_body_bytes+' bytes'),element('p','Draft generation: '+(data.permissions['draft.generate']?'được phép':'bị tắt')),element('small','Không hiển thị secret hoặc credential hash.'));
    renderOpenClawSettings(data.settings.openclaw);
    renderSeoSkills(data.settings.seo_skills||[]);
    $('tools-admin').hidden=!state.me?.owner;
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
    const [overview,tasks,memory,agents,approvals,usage,events,settings,permissions,knowledge,systemReports,researchPolicy,researchRuns,chat,bridge,sheets]=await Promise.all([
      api('overview'+query),api('tasks'+query+'&limit='+size+'&offset='+state.taskOffset),api('memory'+query+'&limit='+size+'&offset='+state.memoryOffset),
      api('agent-registry'+query),api('approvals'+query),api('usage'+query),api('events'+query+'&limit=50&offset='+state.logOffset),api('settings'+query),api('permissions'+query),api('knowledge'+query).catch(error=>{if(error.message==='Tool permission denied')return [];throw error;}),api('system-checks'+query+'&limit=5'),api('research/settings'+query),api('research/runs'+query+'&limit=5'),api('chat'+query+'&limit=50'),state.me.owner?api('local-bridge'+query):null,
      state.me.owner?api('google-sheets/sources'+query).catch(error=>{if(error.status===404)return {unavailable:true};throw error;}):null
    ]);
    if(generation!==state.generation||project!==state.project||!state.token)return;
    state.data={overview,tasks,memory,agents,approvals,usage,events,settings,permissions,knowledge,systemReports,researchPolicy,researchRuns,chat,bridge,sheets};render();
    if(state.view==='settings'&&state.me.owner){
      await Promise.all([loadOpenClawAgents(),
        $('tools-admin').dataset.project!==String(project)||$('tools-admin').dataset.permissions!==JSON.stringify(permissions)?loadTools():null]);
    }
    if(state.view==='tasks'&&!$('task-detail').hidden)await openTask({id:Number($('task-detail').dataset.taskId),project_id:project},true);
  }
  async function enqueue(task) {
    const acknowledged=task.status!=='blocked'||confirm('Đã kiểm tra lý do blocked và khả năng request trước đã tính phí?');if(!acknowledged)return;
    const response=await fetch('/api/tasks/'+task.id+'/enqueue?project_id='+task.project_id,{method:'POST',headers:{Authorization:'Bearer '+state.token,'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},body:JSON.stringify({acknowledge_ambiguous_cost:task.status==='blocked'})});
    const body=await response.json();if(!response.ok)throw Error(body.detail||'Không enqueue được.');notify('Đã lưu job. Worker cần chạy để xử lý.');await refresh();
    if(state.project===task.project_id)await openTask({...task,status:'queued'});
  }
  function selectedSeoAudit() {
    if(state.data?.overview.project_id===state.project)
      return state.data.settings.seo_skills?.find(skill=>skill.id==='seo-audit'&&skill.status==='available');
  }
  function renderSeoSkills(skills) {
    const audit=selectedSeoAudit();
    const details=$('seo-audit-skill');
    if(audit){
      const link=element('a','Nguồn Skill trên GitHub');
      link.href=audit.source;link.target='_blank';link.rel='noopener noreferrer';
      details.replaceChildren(element('p',audit.scope),element('p','Phiên bản '+audit.version+' · '+audit.license),link);
      if(!state.me?.owner)details.append(element('p','Owner có quyền đưa lượt kiểm tra vào hàng đợi.','muted'));
    }else details.replaceChildren(empty('Máy chủ chưa có Skill kiểm tra SEO.'));
    $('seo-skill-candidates').replaceChildren(...skills.filter(skill=>skill.status==='candidate').map(skill=>{
      const item=element('article',undefined,'task-card');
      item.append(element('h3',skill.label),element('p',skill.scope));
      return item;
    }));
  }
  function seoAuditEvidence(report) {
    const section=element('section');
    section.append(element('h3','Kết quả kiểm tra SEO'),element('p',report.pages_checked+' trang HTML đã kiểm tra.'));
    for(const page of report.pages){
      const item=element('article',undefined,'task-card');
      item.append(element('h4',page.url),element('p','Crawl lúc '+new Date(page.fetched_at*1000).toLocaleString('vi-VN')));
      if(page.findings.length)item.append(table(['Quan sát','Ưu tiên','Đề xuất'],
        page.findings.map(finding=>[finding.observation,finding.priority,finding.recommendation])));
      else item.append(element('p','Chưa thấy vấn đề trong các trường đã quan sát.'));
      if(page.unobserved_fields.includes('description'))item.append(element('p','Bản crawl này chưa lưu meta description.','muted'));
      const provenance=element('details');
      provenance.append(element('summary','Bằng chứng crawl'),element('p','Lượt crawl '+page.run_id),element('p',page.body_sha256,'hash'));
      item.append(provenance);section.append(item);
    }
    for(const gap of report.gaps)section.append(element('p',gap,'muted'));
    return section;
  }
  async function openTask(task,silent=false) {
    const project=task.project_id, generation=++state.detailGeneration;route('tasks');
    if(!silent)$('task-detail').hidden=true;
    const [currentTask,artifacts,events]=await Promise.all([api(`tasks/${task.id}?project_id=${project}`),api(`tasks/${task.id}/artifacts?project_id=${project}`),api(`tasks/${task.id}/events?project_id=${project}`)]);
    if(state.project!==project||generation!==state.detailGeneration)return;
    task=currentTask;
    const panel=$('task-detail');panel.hidden=false;panel.dataset.taskId=task.id;panel.replaceChildren(element('h2','Nhiệm vụ #'+task.id),chip(task.status),element('p',task.request));
    const actions=element('div',undefined,'actions');
    const current=artifacts[0], workflow=task.workflow;
    if(['pending','failed','revision','blocked'].includes(task.status))actions.append(action('Đưa vào hàng đợi',()=>enqueue(task),
      canWrite()&&(workflow?.skill!=='seo-audit'||state.me.owner)));
    if(task.recovery_available)actions.append(action('Phục hồi run bị treo',async()=>{if(!confirm('Provider có thể vẫn đang chạy hoặc đã tính phí. Chỉ phục hồi sau khi kiểm tra; không tự retry.'))return;await api(`tasks/${task.id}/recover?project_id=${project}`,{});await refresh();if(state.project===project&&state.token)await openTask(task);},canWrite()));
    if(!['approved','cancelled','succeeded','executing'].includes(task.status))actions.append(action('Hủy nhiệm vụ',async()=>{
      const result=await api(`tasks/${task.id}/cancel?project_id=${project}`,{});
      if(state.project===project&&state.token&&result.openclaw){
        notify(result.openclaw.gateway_aborted?'Gateway đã xác nhận hủy.':result.openclaw.status==='cancel_requested'?
          'Đã hủy nhiệm vụ trong AIBotManh. Gateway chưa xác nhận hủy.':'Đã hủy nhiệm vụ trước khi gửi đến Gateway.');
      }
      await refresh();
      if(state.project===project&&state.token)await openTask({...task,status:'cancelled'});
    },canWrite(),'danger'));
    const qa=workflow?.results?.qa;
    const attest=qa?.status==='needs_evidence_review'||workflow?.results?.learning?.status==='candidate';
    if(workflow){
      const plan=element('ol');
      for(const step of workflow.plan.steps){
        const result=workflow.results?.[step.agent];
        const execution=workflow.steps?.find(item=>item.role===step.agent);
        plan.append(element('li',step.agent+' · '+step.output+(execution?' · '+execution.state:'')+(result?' · '+result.status:'')));
      }
      panel.append(element('h3','Kế hoạch Agent'),plan);
      if(workflow.results?.seo?.skill?.id==='seo-audit')panel.append(seoAuditEvidence(workflow.results.seo));
      for(const reason of workflow.plan.blocked_actions)panel.append(element('p',reason,'muted'));
      if(workflow.job_error)panel.append(element('p',workflow.job_error,'error'));
      if(workflow.results&&Object.keys(workflow.results).length){
        const evidence=element('details');
        evidence.append(element('summary','Kết quả của các Agent'),element('pre',JSON.stringify(workflow.results,null,2)));
        panel.append(evidence);
      }
    }
    if(task.status==='review'&&current){actions.append(action('Duyệt đúng phiên bản v'+current.version,async()=>{const feedback=attest?prompt('Ghi xác nhận của owner sau khi đọc bằng chứng và đánh giá.'):'';if(feedback===null)return;await api(`tasks/${task.id}/review?project_id=${project}`,{action:'approve',artifact_version_id:current.id,feedback});await refresh();if(state.project===project&&state.token)await openTask({...task,status:'approved'});},state.me.owner&&qa?.status!=='needs_revision','primary'),action('Yêu cầu sửa',async()=>{const feedback=prompt('Phản hồi cho bản nháp v'+current.version);if(feedback===null)return;await api(`tasks/${task.id}/review?project_id=${project}`,{action:'revise',feedback,artifact_version_id:current.id});await refresh();if(state.project===project&&state.token)await openTask({...task,status:'revision'});},state.me.owner));}
    panel.append(actions);
    if(artifacts.length){const versions=element('div',undefined,'artifact-grid');for(const artifact of artifacts){const box=element('section');box.append(element('h3','Bản nháp v'+artifact.version),element('small',artifact.kind),element('p',artifact.content_hash,'hash'),element('pre',artifact.content));versions.append(box);}panel.append(element('h3','Phiên bản đã lưu'),versions);}else panel.append(empty('Chưa có artifact hoặc kết quả AI.'));
    const timeline=element('div',undefined,'timeline');for(const event of events){const item=element('p',event.event);item.append(element('small',event.created_at+' UTC'));timeline.append(item);}panel.append(element('h3','Timeline'),timeline);
  }
  function submit(id,callback) {$(id).addEventListener('submit',event=>{event.preventDefault();safe(callback,event.submitter);});}
  async function loadCoding() {
    const project=state.project,token=state.token;
    if(!state.me?.owner){$('coding-status').textContent='Chỉ owner có quyền coding; Chat/Memory không tự cấp quyền.';return;}
    const [config,runs]=await Promise.all([api('coding/settings?project_id='+project),api('coding/tasks?project_id='+project)]);
    if(project!==state.project||token!==state.token)return;
    state.coding=config;
    $('coding-status').textContent=config.repository+' · '+(config.enabled?'đã bật':'đang tắt')+' · GitHub credential: '+(config.credential_configured?'đã nhập, chưa xác minh quyền':'chưa cấu hình')+' · model/secret trên GitHub cần cấu hình riêng.';
    if($('coding-settings-form').dataset.project!==String(project)){$('coding-enabled').checked=config.enabled;$('coding-limit').value=config.daily_limit;$('coding-settings-form').dataset.project=String(project);}
    $('coding-runs').replaceChildren(...(runs.length?runs.map(run=>{const card=element('article',undefined,'task-card');card.dataset.codingId=run.id;card.append(chip(run.status),element('p',run.instruction),element('p',run.paths.join(', ')),element('small','Base '+(run.base_sha||'chưa xác minh')),action('Đối chiếu GitHub',async()=>{await api('coding/tasks/'+run.id+'/refresh?project_id='+project,{});if(project===state.project&&token===state.token)await loadCoding();}));for(const [label,url] of [['Workflow',run.remote.workflow_url],['Draft PR / xem diff',run.remote.pull_request_url]])if(url?.startsWith('https://github.com/lexuanmanh3/aibotmanh/')){const link=element('a',label);link.href=url;link.target='_blank';link.rel='noopener noreferrer';card.append(link);}return card;}):[empty('Chưa có coding task; không có kết quả mô phỏng.')]));
    applyPermissions();
  }
  submit('coding-settings-form',async()=>{const project=state.project;await api('coding/settings?project_id='+project,{enabled:$('coding-enabled').checked,daily_limit:Number($('coding-limit').value)},'PUT');if(project===state.project){delete $('coding-settings-form').dataset.project;await loadCoding();}});
  submit('coding-form',async()=>{
    const project=state.project,token=state.token;
    const body={instruction:$('coding-instruction').value,paths:$('coding-paths').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)},serialized=JSON.stringify(body);
    if(state.codingKey&&state.codingPending!==serialized)throw Error('Yêu cầu trước chưa rõ kết quả. Đối chiếu GitHub trước khi thay đổi và gửi lại.');
    state.codingKey ||= crypto.randomUUID();state.codingPending=serialized;
    let result;
    try{result=await api('coding/tasks?project_id='+project,body,'POST',{'Idempotency-Key':state.codingKey});}
    catch(error){if(project===state.project&&token===state.token&&[400,401,402,403,404,409,422,503].includes(error.status)){state.codingKey=null;state.codingPending=null;}throw error;}
    if(project!==state.project||token!==state.token)return;
    state.codingKey=null;state.codingPending=null;$('coding-instruction').value='';await loadCoding();notify('Coding task: '+result.status+'. Chưa có nghĩa code/test hoặc PR đã hoàn thành.');
  });
  $('refresh-coding').addEventListener('click',()=>safe(loadCoding,$('refresh-coding')));
  $('refresh-openclaw').addEventListener('click',()=>safe(loadOpenClawRuns,$('refresh-openclaw')));
  $('refresh-openclaw-agents').addEventListener('click',()=>safe(loadOpenClawAgents,$('refresh-openclaw-agents')));
  $('refresh-openclaw-inventory').addEventListener('click',()=>safe(loadOpenClawInventory,$('refresh-openclaw-inventory')));
  $('read-mcp-catalog').addEventListener('click',()=>safe(()=>useMcp('catalog'),$('read-mcp-catalog')));
  $('check-mcp-tool').addEventListener('click',()=>safe(()=>useMcp('check'),$('check-mcp-tool')));
  submit('knowledge-tool-check',async()=>{
    const scope=state.scopeEpoch, token=state.token;
    await api('tools/knowledge.read/check?project_id='+state.project,{
      agent_id:$('knowledge-tool-agent').value,query:$('knowledge-tool-query').value,
    });
    if(scope===state.scopeEpoch&&token===state.token)await loadTools();
  });
  $('cancel-agent-edit').addEventListener('click',()=>editOpenClawAgent());
  submit('openclaw-agent-form',async()=>{
    const project=state.project,token=state.token,agent=state.managedAgentEdit;
    const current=()=>project===state.project&&token===state.token;
    const path='openclaw/managed-agents'+(agent?'/'+agent.id:'')+'?project_id='+project;
    const spec={name:$('managed-agent-name').value,model:$('managed-agent-model').value,
      attested_text_only:$('managed-agent-attest').checked};
    const headers={};
    if(agent){spec.revision=agent.revision;}
    else{
      const payload=JSON.stringify(spec);
      if(state.managedAgentCreate?.payload!==payload){
        state.managedAgentCreate={payload,key:crypto.randomUUID()};
      }
      headers['Idempotency-Key']=state.managedAgentCreate.key;
    }
    try{await api(path,spec,agent?'PUT':'POST',headers);}
    catch(error){
      if(current()){
        if(!agent&&error.status===409)editOpenClawAgent();
        await loadOpenClawAgents().catch(()=>{});
      }
      throw error;
    }
    if(current()){editOpenClawAgent();await loadOpenClawAgents();}
  });
  submit('openclaw-form',async()=>{
    const project=state.project,token=state.token;
    await api('openclaw/settings?project_id='+project,{
      gateway_url:$('openclaw-url').value,agent_id:$('openclaw-agent').value,
      model:$('openclaw-model').value,max_tokens:Number($('openclaw-cap').value),
      enabled:$('openclaw-enabled').checked,attested_text_only:$('openclaw-attest').checked
    },'PUT');
    if(project===state.project&&token===state.token){$('openclaw-probe-result').textContent='';await refresh();}
  });
  submit('openclaw-probe-form',async()=>{
    const project=state.project,token=state.token,secret=$('openclaw-token').value;
    $('openclaw-token').value='';
    $('openclaw-probe-result').textContent='Đang kiểm tra…';
    try{
      const result=await api('openclaw/probe?project_id='+project,{
        gateway_url:$('openclaw-url').value,token:secret||null
      });
      if(project===state.project&&token===state.token)$('openclaw-probe-result').textContent='Đã kết nối Gateway · giao thức '+result.protocol;
    }catch(error){
      if(project===state.project&&token===state.token)$('openclaw-probe-result').textContent='Chưa kết nối được Gateway.';
      throw error;
    }
  });
  async function openKnowledge(id) {
    const project=state.project,generation=++state.knowledgeGeneration;
    const [item,versions]=await Promise.all([api(`knowledge/${id}?project_id=${project}`),api(`knowledge/${id}/versions?project_id=${project}`)]);
    if(project!==state.project||generation!==state.knowledgeGeneration)return;
    const panel=$('knowledge-detail');panel.hidden=false;panel.dataset.knowledgeId=id;
    panel.replaceChildren(element('h2',item.title),chip(item.status),element('p','Xác nhận: '+(item.confirmed_by||'Chưa có')+' · URL nguồn chưa được fetch tự động.','muted'));
    const current=versions.find(version=>version.id===item.current_version);
    if(item.status==='candidate'&&current){const form=element('form'),label=element('label','Ghi nhận kiểm chứng của owner');form.id='knowledge-review-form';label.htmlFor='knowledge-attestation';const field=element('textarea');field.id='knowledge-attestation';field.required=true;field.maxLength=2000;const approve=element('button','Xác nhận version hiện tại','primary');approve.type='submit';approve.disabled=!state.me.owner;form.append(label,field,approve);form.addEventListener('submit',event=>{event.preventDefault();safe(async()=>{await api(`knowledge/${id}/review?project_id=${project}`,{version_id:current.id,decision:'confirm',attestation:field.value});await refresh();await openKnowledge(id);},approve);});panel.append(form,action('Từ chối candidate',async()=>{const attestation=prompt('Lý do từ chối');if(attestation===null)return;await api(`knowledge/${id}/review?project_id=${project}`,{version_id:current.id,decision:'reject',attestation});await refresh();await openKnowledge(id);},state.me.owner));}
    for(const version of versions){const detail=element('details');if(version.id===item.current_version)detail.open=true;detail.append(element('summary','Version '+version.version+(version.id===item.current_version?' · đang chọn':'')),element('p',version.source_label+' · '+version.source_status,'muted'),element('p',version.source_url||'Văn bản được cung cấp trực tiếp.','hash'),element('p',version.content_hash,'hash'),element('pre',version.content));if(version.id!==item.current_version)detail.append(action('Khôi phục và xác nhận version này',async()=>{const attestation=prompt('Ghi nhận owner về rollback');if(attestation===null)return;await api(`knowledge/${id}/rollback?project_id=${project}`,{version_id:version.id,attestation});await refresh();await openKnowledge(id);},state.me.owner));panel.append(detail);}
    if(current){const form=element('form'),label=element('label','Đề xuất version mới (đưa về candidate)');label.htmlFor='knowledge-new-content';const field=element('textarea');field.id='knowledge-new-content';field.maxLength=200000;field.required=true;field.value=current.content;const button=element('button','Lưu version mới');button.disabled=!canWrite();form.append(label,field,button);form.addEventListener('submit',event=>{event.preventDefault();safe(async()=>{await api(`knowledge/${id}/versions?project_id=${project}`,{content:field.value,source_label:current.source_label,source_url:current.source_url});await refresh();await openKnowledge(id);},button);});panel.append(form);}
    panel.append(action('Xóa Knowledge và các phiên bản',async()=>{if(!confirm('Xóa nguồn/version/FTS của mục này? Draft và backup đã tạo có retention riêng.'))return;await api(`knowledge/${id}?project_id=${project}`,undefined,'DELETE');panel.hidden=true;await refresh();},state.me.owner,'danger'));
  }
  submit('login-form',async()=>{try{state.token=$('token').value;state.me=await api('me');await loadProjects();await refresh();$('token').value='';$('login-error').hidden=true;$('login').hidden=true;$('workspace').hidden=false;$('role').textContent=state.me.owner?'Owner':state.me.role+' · project scoped';route('overview');}catch(error){state.token='';$('login-error').textContent=error.message;$('login-error').hidden=false;}});
  submit('task-form',async()=>{const project=state.project;const result=await api('manager/tasks',{project_id:project,request:$('request').value});if(result.status!=='resolved'){notify(result.message);return;}if(state.project===project)$('request').value='';state.taskOffset=0;await refresh();notify('Đã tạo nhiệm vụ #'+result.task_id+'. Chưa chạy AI.');route('tasks');});
  $('add-run-task').addEventListener('click',()=>safe(async()=>{const project=state.project,text=$('request').value.trim();if(!text)throw Error('Vui lòng nhập yêu cầu nhiệm vụ.');const result=await api('manager/tasks',{project_id:project,request:text});if(result.status!=='resolved'){notify(result.message);return;}if(state.project===project&&state.token)$('request').value='';if(!state.token)return;try{await api('tasks/'+result.task_id+'/enqueue?project_id='+project,{acknowledge_ambiguous_cost:false},'POST',{'Idempotency-Key':crypto.randomUUID()});}catch(error){if(state.project===project&&state.token){state.taskOffset=0;await refresh();}throw Error('Đã tạo nhiệm vụ #'+result.task_id+' (pending) nhưng không đưa vào hàng đợi được: '+error.message);}if(state.project===project&&state.token){state.taskOffset=0;await refresh();notify('Đã tạo nhiệm vụ #'+result.task_id+' và đưa vào hàng đợi để worker tự xử lý.');await openTask({id:result.task_id,project_id:project});}},$('add-run-task')));
  submit('chat-form',async()=>{
    const project=state.project,message=$('chat-input').value.trim();
    if(!message)return;
    const sourceIds=selectedSheets();
    const body=sourceIds.length?{message,sheet_source_ids:sourceIds}:{message};
    const headers={'X-Chat-Runtime':state.data.settings.openclaw.enabled?'openclaw':'direct'};
    if(state.data.settings.openclaw.enabled){
      const fingerprint=JSON.stringify(body);
      if(state.openclawChatKey?.fingerprint!==fingerprint)state.openclawChatKey={fingerprint,key:crypto.randomUUID()};
      headers['Idempotency-Key']=state.openclawChatKey.key;
    }
    notify('Đang chờ AI trả lời…');
    try{
      await api('chat?project_id='+project,body,'POST',headers);
      if(state.project===project&&state.token){
        state.openclawChatKey=null;
        if($('chat-input').value.trim()===message)$('chat-input').value='';
        notify('');await refresh();
      }
    }catch(error){
      if(state.project===project)notify('');
      throw error;
    }
  });
  submit('sheet-source-form',async()=>{
    const project=state.project,token=state.token;
    await api('google-sheets/sources?project_id='+project,{
      label:$('sheet-label').value,url:$('sheet-url').value,cell_range:$('sheet-range').value
    });
    if(project===state.project&&token===state.token){$('sheet-source-form').reset();await refresh();notify('Đã lưu nguồn Google Sheets cho dự án.');}
  });
  $('plan-sheet-week').addEventListener('click',()=>{
    if(!selectedSheets().length){notify('Chọn các nguồn Sheets cần dùng trước khi lên kế hoạch.');return;}
    const input=$('chat-input');
    const prompt='Dựa trên các vùng Google Sheets được chọn, hãy lập kế hoạch SEO cho tuần mới. Với mỗi việc, ghi mức ưu tiên, URL hoặc từ khóa, lý do từ dữ liệu, điều kiện để bắt đầu và tiêu chí hoàn thành. Dẫn tên nguồn và số dòng. Ghi riêng dữ liệu cần bổ sung trước khi triển khai.';
    input.value=input.value.trim()?(input.value.trim()+'\n\n'+prompt).slice(0,input.maxLength):prompt;
    input.focus();
  });
  $('chat-input').addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();if(!$('send-chat').disabled&&$('chat-input').value.trim())$('chat-form').requestSubmit($('send-chat'));}});
  $('clear-chat').addEventListener('click',()=>safe(async()=>{const project=state.project;if(!confirm('Xóa lịch sử hội thoại của dự án này? Thống kê ngân sách đã dùng vẫn được giữ nguyên.'))return;await api('chat?project_id='+project,undefined,'DELETE');if(state.project===project&&state.token){notify('Đã xóa lịch sử chat của dự án.');await refresh();}},$('clear-chat')));
  submit('project-form',async()=>{const result=await api('projects',{name:$('name').value,description:$('description').value});$('name').value='';$('description').value='';await loadProjects(result.id);$('task-detail').hidden=true;await refresh();notify('Đã tạo project; chưa có dữ liệu hoặc tích hợp bên ngoài.');});
  submit('memory-form',async()=>{const project=state.project;await api('memory',{project_id:project,content:$('memory').value});if(state.project===project)$('memory').value='';state.memoryOffset=0;await refresh();});
  submit('knowledge-form',async()=>{const project=state.project;await api('knowledge?project_id='+project,{title:$('knowledge-title').value,kind:$('knowledge-kind').value,source_label:$('knowledge-source').value,source_url:$('knowledge-url').value,content:$('knowledge-content').value});if(state.project===project)for(const id of ['knowledge-title','knowledge-source','knowledge-url','knowledge-content'])$(id).value='';await refresh();notify('Đã tạo candidate. Chưa được dùng như fact trước owner confirmation.');});
  submit('knowledge-search-form',async()=>{const project=state.project,query=$('knowledge-query').value;const results=await api('knowledge/search?project_id='+project+'&q='+encodeURIComponent(query));if(project!==state.project)return;$('knowledge-results').replaceChildren(...(results.length?results.map(result=>{const card=element('article',undefined,'task-card');card.append(element('h3',result.title),element('small',result.verification+' · '+result.source_status),element('pre',result.excerpt),element('p',result.content_hash,'hash'),action('Mở nguồn / versions',()=>openKnowledge(result.id)));return card;}):[empty('Không có Knowledge confirmed, còn hiệu lực khớp từ khóa.')]));});
  $('ai-mode').addEventListener('change',()=>{
    clearOAuthLink();
    $('ai-api-key').value='';
    resetAiCatalog();
    const saved=state.data?.settings.ai_connection;
    $('ai-model').value=aiModes.value===saved?.mode?saved.model:'';
    applyPermissions();
  });
  $('ai-api-key').addEventListener('input',()=>{resetAiCatalog();applyPermissions();});
  for(const id of ['ai-model','ai-cloud-project','ai-location'])$(id).addEventListener('input',()=>{
    clearOAuthLink();applyPermissions();
  });
  $('ai-model-picker').addEventListener('change',()=>{
    if($('ai-model-picker').value)$('ai-model').value=$('ai-model-picker').value;
    applyPermissions();
  });
  $('load-ai-models').addEventListener('click',()=>safe(async()=>{
    const {project,token}=state;
    const {mode,api_key}=aiDraft();
    resetAiCatalog('Đang tải danh sách model…');
    const epoch=state.aiCatalogEpoch;
    const current=()=>token===state.token&&project===state.project&&epoch===state.aiCatalogEpoch;
    try{
      const result=await api('ai-connections/models?project_id='+project,{mode,api_key});
      if(!current())return;
      const picker=$('ai-model-picker');
      picker.replaceChildren(new Option('Chọn model…',''),...result.models.map(model=>new Option(model,model)));
      picker.value=result.models.includes($('ai-model').value)?$('ai-model').value:'';
      $('ai-catalog').hidden=!result.models.length;
      $('ai-catalog-status').textContent=result.models.length?
        ('Đã tải '+result.models.length+' model'+(result.partial?' trong danh sách giới hạn.':'.')+' Chọn model rồi lưu cho dự án.'):
        'Provider chưa trả model phù hợp. Bạn có thể nhập Model ID đã được cấp.';
      if(result.models.length&&document.activeElement===$('load-ai-models'))picker.focus();
    }catch(error){
      if(current())$('ai-catalog-status').textContent=aiReason(error.message);
    }
  },$('load-ai-models')));
  $('go-openclaw-settings').addEventListener('click',()=>{
    route('settings');
    $('openclaw-heading').focus();
    $('openclaw-heading').scrollIntoView({block:'start'});
  });
  submit('ai-connection-form',async()=>{
    const {project,token}=state,body=aiDraft();
    $('ai-api-key').value='';
    clearOAuthLink();const result=await api('ai-connections?project_id='+project,body,'PUT');
    if(project===state.project&&token===state.token){
      if(body.api_key)resetAiCatalog();
      state.aiCheck=null;state.aiRequestKey=null;
      reportRevocation(result);
      delete $('ai-connection-form').dataset.project;await refresh();
    }
  });
  $('start-ai-oauth').addEventListener('click',()=>safe(async()=>{
    const {project,token}=state,mode=aiModes.value;clearOAuthLink();
    const draft=JSON.stringify(aiDraft()),revision=state.data.settings.ai_connection.revision;
    const result=await api('ai-connections/oauth/start?project_id='+project,{});
    if(project!==state.project||token!==state.token||draft!==JSON.stringify(aiDraft())||
      revision!==state.data?.settings.ai_connection.revision)return;
    const url=new URL(result.authorize_url);
    const expected=mode==='chatgpt_oauth'?'https://auth.openai.com':'https://accounts.google.com';
    if(url.origin!==expected)throw Error('Địa chỉ uỷ quyền không hợp lệ.');
    const link=$('open-ai-oauth');link.href=url.href;
    link.textContent=mode==='chatgpt_oauth'?'Continue with ChatGPT':'Tiếp tục với Google';link.hidden=false;
  },$('start-ai-oauth')));
  $('open-ai-oauth').addEventListener('click',()=>setTimeout(clearOAuthLink,0));
  $('check-ai-connection').addEventListener('click',()=>safe(async()=>{
    const {project,token}=state;
    const {revision,resolved_model:model}=state.data.settings.ai_connection;
    if(state.aiRequestKey?.revision!==revision)state.aiRequestKey={revision,key:crypto.randomUUID()};
    const current=()=>project===state.project&&token===state.token&&revision===state.data?.settings.ai_connection.revision;
    state.aiCheck={revision,model,state:'running',message:'Đang chờ phản hồi từ model…'};
    renderAiCheck(state.aiCheck);
    let result;
    try{
      result=await api('ai-connections/test?project_id='+project,{revision},'POST',
        {'Idempotency-Key':state.aiRequestKey.key});
    }catch(error){
      if(!current())return;
      if(error.status&&error.status<500)state.aiRequestKey=null;
      state.aiCheck={revision,model,state:'error',message:'Chạy thử chưa thành công',preview:aiReason(error.message)};
      renderAiCheck(state.aiCheck);
      return;
    }
    if(!current())return;
    state.aiRequestKey=null;
    state.aiCheck={revision,model:result.model,state:'verified',message:'Đã nhận phản hồi cho yêu cầu thử',preview:result.preview};
    renderAiCheck(state.aiCheck);
    await refresh();
  },$('check-ai-connection')));
  $('disconnect-ai-connection').addEventListener('click',()=>safe(async()=>{
    if(!confirm('Ngắt kết nối AI và xóa các API key đã lưu trong dashboard của dự án này?'))return;
    const {project,token}=state;clearOAuthLink();
    $('ai-api-key').value='';
    const result=await api('ai-connections?project_id='+project,undefined,'DELETE');
    if(project===state.project&&token===state.token){
      state.aiCheck=null;state.aiRequestKey=null;resetAiCatalog();
      reportRevocation(result);
      delete $('ai-connection-form').dataset.project;await refresh();
    }
  },$('disconnect-ai-connection')));
  $('start-workflow').addEventListener('click',()=>safe(async()=>{
    const {project,token}=state, request=$('request').value.trim();
    if(!request)throw Error('Vui lòng nhập yêu cầu nhiệm vụ.');
    if(state.workflowSubmission?.request!==request)state.workflowSubmission={request,key:crypto.randomUUID()};
    const result=await api('manager/workflows',{project_id:project,request},'POST',
      {'Idempotency-Key':state.workflowSubmission.key});
    if(project!==state.project||token!==state.token)return;
    state.workflowSubmission=null;
    if(!result.task_id){notify(result.message);return;}
    $('request').value='';state.taskOffset=0;await refresh();
    if(project===state.project&&token===state.token)await openTask({id:result.task_id,project_id:project});
  },$('start-workflow')));
  $('run-seo-audit').addEventListener('click',()=>safe(async()=>{
    const {project,token}=state, audit=selectedSeoAudit();
    if(!audit||!state.me?.owner)return;
    if(state.seoAuditSubmission?.sha256!==audit.sha256)
      state.seoAuditSubmission={sha256:audit.sha256,key:crypto.randomUUID()};
    const result=await api('manager/workflows',{project_id:project,request:'Kiểm tra SEO kỹ thuật',
      seo_audit_sha256:audit.sha256},'POST',{'Idempotency-Key':state.seoAuditSubmission.key});
    if(project!==state.project||token!==state.token)return;
    if(!result.task_id)throw Error(result.message||'Chưa tạo được nhiệm vụ SEO.');
    state.seoAuditSubmission=null;state.taskOffset=0;await refresh();
    if(project===state.project&&token===state.token)await openTask({id:result.task_id,project_id:project});
  },$('run-seo-audit')));
  for(const [id,mode] of [['bridge-start','running'],['bridge-pause','paused'],['bridge-stop','stopped']]){
    $(id).addEventListener('click',()=>safe(async()=>{
      const {project,token}=state;
      await api('local-bridge?project_id='+project,{mode},'PUT');
      if(project===state.project&&token===state.token)await refresh();
    },$(id)));
  }
  $('bridge-poll').addEventListener('click',()=>safe(async()=>{
    const {project,token}=state;
    const result=await api('local-bridge/poll?project_id='+project,{});
    if(project===state.project&&token===state.token){
      notify('Đã nhập '+result.imported+' Issue · '+result.duplicates+' đã có · '+result.ignored+' bỏ qua.');
      await refresh();
    }
  },$('bridge-poll')));
  submit('budget-form',async()=>{await api('projects/'+state.project+'/budget',{request_limit:Number($('request-limit').value),output_token_limit:Number($('token-limit').value)},'PUT');await refresh();notify('Đã lưu giới hạn project.');});
  $('pause-project').addEventListener('click',()=>safe(async()=>{await api('projects/'+state.project+'/pause',{paused:!state.data.overview.paused},'PUT');await refresh();},$('pause-project')));
  $('toggle-generation').addEventListener('click',()=>safe(async()=>{await api('projects/'+state.project+'/permissions',{tool:'draft.generate',enabled:!state.data.permissions['draft.generate']},'PUT');await refresh();},$('toggle-generation')));
  $('worker-tick').addEventListener('click',()=>safe(async()=>{const result=await api('worker/run-once?project_id='+state.project,{});await refresh();notify('Worker: '+result.status+(result.reason?' · '+result.reason:''));},$('worker-tick')));
  $('run-system-check').addEventListener('click',()=>safe(async()=>{const project=state.project;const result=await api('system-checks?project_id='+project,{});await refresh();if(project===state.project)notify('Đã kiểm tra hệ thống: '+result.status+'. Không tự sửa dữ liệu.');},$('run-system-check')));
  submit('research-settings-form',async()=>{const project=state.project;await api('research/settings?project_id='+project,{hosts:$('research-hosts').value.split(',').map(s=>s.trim()).filter(Boolean),enabled:$('research-enabled').checked,attestation:$('research-attestation').value},'PUT');if(project===state.project){delete $('research-settings-form').dataset.project;$('research-attestation').value='';}await refresh();});
  submit('research-form',async()=>{const project=state.project;const result=await api('research/runs?project_id='+project,{urls:$('research-urls').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean)});await refresh();if(project===state.project)notify('Public crawl: '+result.status+'. Chưa tự xác nhận Knowledge hoặc lấy analytics.');});
  $('project').addEventListener('change',()=>safe(async()=>{state.project=Number($('project').value);state.taskOffset=state.memoryOffset=state.logOffset=0;resetProjectView();notify('');await refresh();}));
  $('refresh').addEventListener('click',()=>safe(refresh,$('refresh')));
  $('logout').addEventListener('click',disconnect);
  $('task-filter').addEventListener('change',()=>{if(state.data)render();});
  for(const button of document.querySelectorAll('[data-view]'))button.addEventListener('click',()=>route(button.dataset.view));
  for(const button of document.querySelectorAll('[data-open-view]'))button.addEventListener('click',()=>route(button.dataset.openView));
  $('test-research').addEventListener('click',()=>{route('research');if(state.data?.researchPolicy.hosts.includes('vimicro.vn')&&!$('research-urls').value)$('research-urls').value='https://vimicro.vn/';});
  for(const [prefix,key,step] of [['tasks','taskOffset',size],['memory','memoryOffset',size],['logs','logOffset',50]])for(const direction of ['prev','next'])$(prefix+'-'+direction).addEventListener('click',()=>safe(async()=>{state[key]=Math.max(0,state[key]+(direction==='prev'?-step:step));await refresh();}));
  setInterval(()=>{if(state.token&&state.project&&!document.hidden)safe(refresh);},5000);
})();
