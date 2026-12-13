/* Actual browser + Uvicorn smoke. Model server is an explicitly labeled fixture. */
'use strict';
const fs=require('fs'),path=require('path'),os=require('os'),http=require('http'),crypto=require('crypto');
const {spawn}=require('child_process');
const root=path.resolve(__dirname,'..');
const dataRoot=path.join(root,'data');fs.mkdirSync(dataRoot,{recursive:true});
const temp=fs.mkdtempSync(path.join(dataRoot,'browser-smoke-'));
const python=process.platform==='win32'?path.join(root,'.venv','Scripts','python.exe'):path.join(root,'.venv','bin','python');
const browserCandidates=process.platform==='win32'
  ?['C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe','C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe']
  :process.platform==='darwin'
  ?['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge','/Applications/Chromium.app/Contents/MacOS/Chromium','/Applications/Brave Browser.app/Contents/MacOS/Brave Browser']
  :['/usr/bin/chromium','/usr/bin/chromium-browser','/usr/bin/google-chrome','/usr/bin/microsoft-edge'];
const browserPath=process.env.AIBOTMANH_TEST_BROWSER||browserCandidates.find(p=>fs.existsSync(p));
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let server,browser,socket,modelServer,mcpServer,modelCount=0,failModel=false;
const playwrightMode=process.argv.includes('--playwright');
const openClawFixture=process.env.AIBOTMANH_OPENCLAW_SMOKE==='1';
const checks=[];
const token=crypto.randomBytes(32).toString('base64url');
async function waitUntil(fn,label,timeout=15000){const start=Date.now();while(Date.now()-start<timeout){try{if(await fn())return;}catch{}await delay(100);}throw Error('Timeout: '+label);}
function check(name,condition){if(!condition)throw Error(name);checks.push(name);}
async function listen(server){await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});return server.address().port;}
let nextId=0;const pending=new Map();
async function cdp(method,params={},sessionId){const id=++nextId;return new Promise((resolve,reject)=>{const timer=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout: '+method));},20000);pending.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params,...(sessionId?{sessionId}:{})}));});}
let session;
async function evaluate(expression){const result=await cdp('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true},session);if(result.exceptionDetails)throw Error('Browser evaluation failed');return result.result?.value;}
async function waitDOM(expression,label){await waitUntil(()=>evaluate(expression),label);}
async function click(selector){await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);}
async function fill(id,value){await evaluate(`document.getElementById(${JSON.stringify(id)}).value=${JSON.stringify(value)}`);}
async function submit(id){await evaluate(`document.getElementById(${JSON.stringify(id)}).requestSubmit()`);}
async function taskDetail(){await click('#tasks .task-card button');await waitDOM(`!document.getElementById('task-detail').hidden`,'task detail');}
async function clickDetail(label){await evaluate(`[...document.querySelectorAll('#task-detail button')].find(b=>b.textContent.startsWith(${JSON.stringify(label)})).click()`);}
async function tick(){await click('[data-view="office"]');await click('#worker-tick');await waitDOM(`!document.getElementById('worker-tick').disabled`,'worker completion');}
async function main(){
  if(playwrightMode&&!process.env.PLAYWRIGHT_TEST_PYTHON)throw Error('Run python scripts/playwright_sandbox_smoke.py');
  if(!browserPath)throw Error('No installed test browser. Set AIBOTMANH_TEST_BROWSER; no browser will be installed automatically.');
  modelServer=http.createServer((req,res)=>{let body='';req.on('data',chunk=>body+=chunk);req.on('end',()=>{res.setHeader('Content-Type','application/json');if(failModel){res.statusCode=503;res.end(JSON.stringify({error:'TEST FIXTURE outage'}));}else{modelCount++;const text='BROWSER TEST FIXTURE ONLY — version '+modelCount;
    const messages=JSON.parse(body).messages;
    const structured=messages?.[0]?.content.includes('Chỉ trả JSON');
    const sheetEvidence=messages?.[0]?.content.includes('google_sheets')&&JSON.parse(messages[1].content).google_sheets;
    const content=structured?JSON.stringify({parts:[{kind:'copy',text}]}):
      sheetEvidence?.[0]?.rows?.[1]?.cells?.[0]==='https://example.com/sheets-browser-fixture'?'SEO SHEETS MODEL FIXTURE: ưu tiên rà internal link':text;
    res.end(JSON.stringify({choices:[{message:{content}}],usage:{prompt_tokens:10,completion_tokens:10}}));}});});
  const modelPort=await listen(modelServer);
  const mcpToken=crypto.randomBytes(24).toString('hex'), mcpProtocol='2025-11-25';
  const mcpTool='read_fixture_summary', mcpSchema={type:'object'};
  const mcpText='MCP BROWSER FIXTURE <img src=x onerror="window.mcpXss=true">';
  let mcpCalls=0;
  mcpServer=http.createServer(async(req,res)=>{
    if(req.method!=='POST'||req.url!=='/mcp'||req.headers.authorization!=='Bearer '+mcpToken){
      res.writeHead(403).end();return;
    }
    const chunks=[];
    for await(const chunk of req)chunks.push(chunk);
    const message=JSON.parse(Buffer.concat(chunks).toString('utf8'));
    if(message.method==='notifications/initialized'){res.writeHead(202).end();return;}
    let result;
    if(message.method==='initialize')result={protocolVersion:mcpProtocol,capabilities:{tools:{}},serverInfo:{name:'browser-fixture'}};
    else if(message.method==='tools/list')result={tools:[{name:mcpTool,inputSchema:mcpSchema,annotations:{readOnlyHint:true}}]};
    else if(message.method==='tools/call'&&message.params.name===mcpTool&&message.params.arguments.project==='VIMICRO-fixture'){
      mcpCalls++;
      result={content:[{type:'text',text:mcpText}]};
    }else{res.writeHead(400).end();return;}
    res.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify({jsonrpc:'2.0',id:message.id,result}));
  });
  const mcpPort=await listen(mcpServer);
  const probe=http.createServer();const port=await listen(probe);await new Promise(resolve=>probe.close(resolve));
  const base='http://127.0.0.1:'+port;
  const env={...process.env};for(const key of Object.keys(env))if(/^(LLM_|OPENAI_|VILAO_API_KEY$|CODING_GITHUB_TOKEN$|AIBOTMANH_(OAUTH_|GOOGLE_|CHATGPT_OAUTH_|OPENAI_|GEMINI_|VILAO_|BRIDGE_|MCP_))/.test(key))delete env[key];
  if(!openClawFixture)for(const key of Object.keys(env))if(key.startsWith('OPENCLAW_'))delete env[key];
  Object.assign(env,{APP_TOKEN:token,DB_PATH:path.join(temp,'browser.db'),LLM_PROVIDER:'openai-compatible',LLM_BASE_URL:'http://127.0.0.1:'+modelPort+'/v1',LLM_MODEL:'explicit-browser-test-fixture'});
  delete env.AIBOTMANH_DATABASE_URL;
  Object.assign(env,{AIBOTMANH_OAUTH_ORIGIN:base,AIBOTMANH_OAUTH_VAULT_KEY:crypto.randomBytes(32).toString('base64url'),
    AIBOTMANH_PROVIDER_VAULT_KEY:crypto.randomBytes(32).toString('base64url'),AIBOTMANH_RUN_MODE:'local-test',
    AIBOTMANH_INSTANCE_ID:crypto.randomBytes(16).toString('hex'),
    AIBOTMANH_GOOGLE_CLIENT_ID:'BROWSER-TEST-FIXTURE.apps.googleusercontent.com',
    AIBOTMANH_SHEETS_CREDENTIALS_FILE:path.join(temp,'sheets-fixture-only'),
    AIBOTMANH_MCP_PROJECT_ID:'1',AIBOTMANH_MCP_URL:'http://127.0.0.1:'+mcpPort+'/mcp',AIBOTMANH_MCP_TOKEN:mcpToken,
    AIBOTMANH_MCP_READ_TOOL:mcpTool,AIBOTMANH_MCP_READ_ARGS:JSON.stringify({project:'VIMICRO-fixture'}),
    AIBOTMANH_MCP_READ_SCHEMA_SHA256:crypto.createHash('sha256').update(JSON.stringify(mcpSchema)).digest('hex')});
  const sheetsFixtureServer=`
import json
import sys
import uvicorn
from aibotmanh import google_sheets

def fixture(url, headers, *, data, **kwargs):
    workbook = 'synthetic_sheets_browser_fixture'
    if url != google_sheets.SHEETS_BASE + workbook + '/values:batchGetByDataFilter':
        raise AssertionError('Unexpected Google Sheets fixture URL')
    return {'spreadsheetId': workbook, 'valueRanges': [{
        'dataFilters': [item],
        'valueRange': {'values': [['URL', 'Trạng thái'], ['https://example.com/sheets-browser-fixture', 'Cần rà']]}
    } for item in json.loads(data)['dataFilters']]}

google_sheets._access_token = lambda: 'browser-fixture-token-only'
google_sheets.json_response = fixture
uvicorn.run('app:app', host='127.0.0.1', port=int(sys.argv[1]), proxy_headers=False)
`;
  server=spawn(python,['-c',sheetsFixtureServer,String(port)],{cwd:root,env,stdio:'ignore',windowsHide:true});
  await waitUntil(async()=>{if(server.exitCode!==null)throw Error('Server exited');return(await fetch(base+'/ready')).ok;},'server ready');
  if(playwrightMode){
    browser=spawn(process.env.PLAYWRIGHT_TEST_PYTHON,[
      path.join(root,'scripts','playwright_sandbox_smoke.py'),'--fixture',base,temp
    ],{stdio:['pipe','inherit','pipe']});
    browser.stdin.on('error',error=>{startupError=error;});
    browser.stdin.write(token+'\n');
  }else browser=spawn(browserPath,['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--no-proxy-server','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--user-data-dir='+path.join(temp,'profile'),'about:blank'],{stdio:['ignore','ignore','pipe'],windowsHide:true});
  const activePort=playwrightMode?path.join(temp,'verified-port'):path.join(temp,'profile','DevToolsActivePort');
  const startupDeadline=Date.now()+(playwrightMode?60000:15000);
  let startupStderr='';
  let startupError;
  let startupExit;
  const captureStartup=chunk=>{startupStderr=(startupStderr+chunk).slice(-4000);};
  browser.stderr.setEncoding('utf8');
  browser.stderr.on('data',captureStartup);
  browser.once('error',error=>{startupError=error;});
  browser.once('exit',(code,signal)=>{startupExit=signal||'exit '+code;});
  try {
    while (!startupError && !startupExit && Date.now()<startupDeadline) {
      if (!socket && fs.existsSync(activePort)) {
        const [debugPort,debugPath]=fs.readFileSync(activePort,'utf8').trim().split(/\r?\n/);
        if (debugPort && debugPath) {
          socket=new WebSocket('ws://127.0.0.1:'+debugPort+debugPath);
          socket.addEventListener('error',()=>{startupError=Error('DevTools WebSocket handshake failed');},{once:true});
        }
      }
      if (socket?.readyState===WebSocket.OPEN) break;
      await delay(100);
    }
    if (startupError || startupExit || socket?.readyState!==WebSocket.OPEN) {
      if (startupExit) await delay(100);
      const reason=startupError?.message||startupExit||'timeout waiting for DevTools';
      const detail=startupStderr.trim();
      throw Error('Browser startup failed ('+browserPath+'): '+reason+(detail?'\n'+detail:''));
    }
  } finally {
    browser.stderr.off('data',captureStartup);
    browser.stderr.resume();
  }
  socket.addEventListener('message',event=>{const message=JSON.parse(event.data);if(message.id&&pending.has(message.id)){const item=pending.get(message.id);pending.delete(message.id);clearTimeout(item.timer);message.error?item.reject(Error(message.error.message)):item.resolve(message.result);}});
  const target=await cdp('Target.createTarget',{url:'about:blank'});
  session=(await cdp('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  const navigation=await cdp('Page.navigate',{url:base},session);
  if(navigation.errorText)throw Error('Dashboard navigation failed: '+navigation.errorText);
  await waitDOM(`document.readyState==='complete'&&!!document.getElementById('connect')`,'dashboard loaded');
  check('login gates private workspace',await evaluate(`!document.getElementById('login').hidden&&document.getElementById('workspace').hidden`));
  await fill('token',token);await submit('login-form');await waitDOM(`!document.getElementById('workspace').hidden`,'owner login');
  check('token cleared from DOM and never stored',await evaluate(`document.getElementById('token').value===''&&localStorage.length===0`));
  check('VIMICRO local agents idle and external coding scope explicit',await evaluate(`document.getElementById('project').selectedOptions[0].textContent==='VIMICRO'&&[...document.querySelectorAll('.agent')].every(n=>n.querySelector('.chip').textContent===(n.dataset.agentId==='developer'?'external':'idle'))`));
  await click('[data-view="coding"]');await waitDOM(`document.getElementById('coding-status').textContent.includes('đang tắt')`,'coding disabled by default');check('coding defaults disabled with no fabricated runs',await evaluate(`document.getElementById('submit-coding').disabled&&!document.querySelector('#coding-runs [data-coding-id]')`));
  let codingPosts=0;const codingKeys=[];
  const codingFixture=async event=>{const message=JSON.parse(event.data);if(message.method!=='Fetch.requestPaused')return;const request=message.params.request;let status=200,body;
    if(request.url.includes('/coding/settings'))body={repository:'lexuanmanh3/aibotmanh',enabled:true,daily_limit:3,credential_configured:true};
    else if(request.method==='POST'){codingPosts++;codingKeys.push(Object.entries(request.headers).find(([key])=>key.toLowerCase()==='idempotency-key')?.[1]);status=codingPosts===1?422:200;body=codingPosts===1?{detail:'CODING UI TEST FIXTURE invalid path'}:{id:'fixture-only',status:'blocked'};}
    else body=[];
    await cdp('Fetch.fulfillRequest',{requestId:message.params.requestId,responseCode:status,responseHeaders:[{name:'Content-Type',value:'application/json'}],body:Buffer.from(JSON.stringify(body)).toString('base64')},message.sessionId);
  };
  socket.addEventListener('message',codingFixture);await cdp('Fetch.enable',{patterns:[{urlPattern:'*/api/coding/*'}]},session);await click('#refresh-coding');await waitDOM(`!document.getElementById('submit-coding').disabled`,'coding fixture enabled');
  await fill('coding-instruction','CODING UI TEST FIXTURE ONLY');await fill('coding-paths','.github/workflows/blocked.yml');await submit('coding-form');await waitDOM(`document.getElementById('error').textContent.includes('CODING UI TEST FIXTURE')&&!document.getElementById('submit-coding').disabled`,'coding fixture422');
  await fill('coding-paths','web/allowed.js');await submit('coding-form');await waitDOM(`document.getElementById('coding-instruction').value===''`,'coding correction retry');check('coding correction after definitive422 uses a fresh idempotency key (intercepted fixture only)',codingPosts===2&&codingKeys[0]&&codingKeys[1]&&codingKeys[0]!==codingKeys[1]);
  await cdp('Fetch.disable',{},session);socket.removeEventListener('message',codingFixture);await click('#refresh-coding');await waitDOM(`document.getElementById('submit-coding').disabled`,'coding actual policy restored');
  await click('[data-view="testing"]');
  check('testing view renders the local-test banner backed by the runtime setting',await evaluate(`document.getElementById('testing-status').textContent.includes('Bản test local')&&!document.getElementById('local-test-banner').hidden`));
  await click('[data-view="chat"]');await fill('chat-input','BROWSER CHAT <img src=x onerror="window.chatXss=true">');await submit('chat-form');
  await waitDOM(`document.querySelectorAll('#chat-messages .chat-msg').length===2`,'chat reply rendered');
  check('chat sends message and renders fixture reply safely as text',await evaluate(`document.getElementById('chat-messages').textContent.includes('BROWSER TEST FIXTURE ONLY — version 1')&&window.chatXss===undefined&&!document.querySelector('#chat-messages img')`));
  await click('[data-view="diagnostics"]');await click('#run-system-check');await waitDOM(`!!document.querySelector('#system-check-reports [data-check-id]')`,'persisted system check');
  check('runtime system auditor renders real persisted check results',await evaluate(`document.getElementById('system-check-reports').textContent.includes('schema_version_mismatch')`));
  await click('[data-view="research"]');await fill('research-hosts','example.org');await fill('research-attestation','OWNER BROWSER TEST FIXTURE: allowed public domain, no network run');await click('#research-enabled');await submit('research-settings-form');await waitDOM(`document.getElementById('research-status').textContent.includes('enabled')`,'research source enabled');
  check('research owner policy persists through real API',await evaluate(`!document.getElementById('run-research').disabled`));
  await fill('research-urls','https://outside.example.net/');await submit('research-form');await waitDOM(`!document.getElementById('error').hidden`,'outside crawl rejected');check('research rejects URL outside project allowlist',await evaluate(`document.getElementById('error').textContent.includes('not allowed')&&!document.querySelector('#research-reports [data-research-id]')`));
  await fill('request','BROWSER TEST ONLY: content draft');await submit('task-form');await waitDOM(`document.querySelector('#tasks .task-card')!==null`,'task persisted');
  await taskDetail();await clickDetail('Đưa vào hàng đợi');await waitDOM(`document.querySelector('#task-detail [data-state="queued"]')!==null`,'queued state');
  check('queue persists and shows actual queued state',true);
  await tick();await click('[data-view="tasks"]');await taskDetail();await waitDOM(`document.querySelector('#task-detail [data-state="review"]')!==null`,'review state');
  check('browser renders artifact from explicit model fixture',await evaluate(`document.getElementById('task-detail').textContent.includes('BROWSER TEST FIXTURE ONLY — version 2')`));
  const firstTask=await evaluate(`Number(document.getElementById('task-detail').dataset.taskId)`);
  // Revision via real API, then browser verifies/executes the resulting persisted state.
  const auth={Authorization:'Bearer '+token,'Content-Type':'application/json'};
  const project=await evaluate(`Number(document.getElementById('project').value)`);
  const artifacts=await(await fetch(base+`/api/tasks/${firstTask}/artifacts?project_id=${project}`,{headers:auth})).json();
  const revision=await fetch(base+`/api/tasks/${firstTask}/review?project_id=${project}`,{method:'POST',headers:auth,body:JSON.stringify({action:'revise',feedback:'BROWSER TEST FIXTURE: new angle',artifact_version_id:artifacts[0].id})});check('exact-version revision accepted',revision.ok);
  await click('#refresh');await waitDOM(`document.querySelector('#tasks [data-state="revision"]')!==null`,'revision refresh');await taskDetail();await clickDetail('Đưa vào hàng đợi');await waitDOM(`document.querySelector('#task-detail [data-state="queued"]')!==null`,'revision queued');await tick();await click('[data-view="tasks"]');await taskDetail();
  await waitDOM(`document.querySelectorAll('#task-detail .artifact-grid section').length===2`,'version history');
  check('both immutable artifact versions displayed',await evaluate(`document.getElementById('task-detail').textContent.includes('version 2')&&document.getElementById('task-detail').textContent.includes('version 3')`));
  await clickDetail('Duyệt đúng phiên bản');await waitDOM(`document.querySelector('#task-detail [data-state="approved"]')!==null`,'approved state');
  check('browser approval binds current version',true);
  await click('[data-view="overview"]');await fill('request','BROWSER TEST ONLY: outage');await submit('task-form');await waitDOM(`document.querySelectorAll('#tasks .task-card').length===2`,'second task');await taskDetail();await clickDetail('Đưa vào hàng đợi');await waitDOM(`document.querySelector('#task-detail [data-state="queued"]')!==null`,'second queued');failModel=true;await tick();await click('[data-view="tasks"]');await taskDetail();
  await waitDOM(`document.querySelector('#task-detail [data-state="blocked"]')!==null`,'blocked provider');check('provider outage is visibly blocked',true);
  await clickDetail('Hủy nhiệm vụ');await waitDOM(`document.querySelector('#task-detail [data-state="cancelled"]')!==null`,'cancel state');check('cancel action updates real task',true);
  failModel=false;
  await click('[data-view="overview"]');await fill('request','Viết nội dung logistics BROWSER WORKFLOW FIXTURE');
  await click('#start-workflow');
  await waitDOM(`document.getElementById('task-detail').textContent.includes('Kế hoạch Agent')&&
    document.querySelector('#task-detail [data-state="queued"]')!==null`,'manager plan and queue');
  check('browser creates a persisted Manager plan and queue job',true);
  await tick();await click('[data-view="tasks"]');await taskDetail();
  await waitDOM(`document.getElementById('task-detail').textContent.includes('ready_for_owner_review')`,'version QA report');
  check('worker displays deterministic QA for structured Content fixture',true);
  check('Manager UI renders durable Content and QA execution states',await evaluate(
    `[...document.querySelectorAll('#task-detail ol li')].filter(n=>n.textContent.includes('succeeded')).length===2`));
  await clickDetail('Duyệt đúng phiên bản');
  await waitDOM(`document.querySelector('#task-detail [data-state="approved"]')!==null`,'workflow approved');
  check('browser approves exact workflow artifact after QA',true);
  await click('[data-view="skills"]');
  await waitDOM(`!document.getElementById('run-seo-audit').disabled`,'SEO skill ready');
  await click('#run-seo-audit');
  await waitDOM(`document.querySelector('#task-detail [data-state="queued"]')!==null`,'SEO skill queued');
  await tick();await click('[data-view="tasks"]');await taskDetail();
  await waitDOM(`document.getElementById('task-detail').textContent.includes('0 trang HTML đã kiểm tra')`,'SEO skill reports missing crawl evidence');
  check('owner runs pinned SEO skill and sees actual missing-source result without a prompt',true);
  await click('[data-view="bridge"]');await click('#bridge-start');
  await waitDOM(`document.getElementById('bridge-status').textContent.includes('Đang nhận Issue')`,'bridge mode running');
  check('bridge blocks polling without an Issues credential',await evaluate(`document.getElementById('bridge-poll').disabled`));
  await click('#bridge-pause');await waitDOM(`document.getElementById('bridge-status').textContent.includes('Tạm dừng')`,'bridge paused');
  await click('#bridge-stop');await waitDOM(`document.getElementById('bridge-status').textContent.includes('Đã dừng')`,'bridge stopped');
  check('owner changes persisted bridge controls',true);
  await click('[data-view="projects"]');await fill('name','BROWSER ISOLATION TEST');await fill('description','TEST FIXTURE ONLY');await submit('project-form');await waitDOM(`document.getElementById('project').selectedOptions[0].textContent==='BROWSER ISOLATION TEST'&&document.getElementById('workspace').dataset.projectId===document.getElementById('project').value&&document.getElementById('workspace').getAttribute('aria-busy')==='false'`,'new project');
  await click('[data-view="memory"]');check('project switch removes VIMICRO memory',await evaluate(`document.getElementById('mem').textContent.includes('Dự án chưa có Memory.')`));
  check('project switch removes system audit reports',await evaluate(`!document.querySelector('#system-check-reports [data-check-id]')`));
  check('project switch clears research policy and inputs',await evaluate(`document.getElementById('research-hosts').value===''&&document.getElementById('research-urls').value===''&&document.getElementById('run-research').disabled`));
  check('project switch removes VIMICRO chat history',await evaluate(`!document.querySelector('#chat-messages .chat-msg')`));
  await fill('memory','BROWSER TEST <img src=x onerror="window.fixtureXss=true">');await submit('memory-form');await waitDOM(`document.getElementById('mem').textContent.includes('<img')`,'safe memory rendering');check('untrusted markup rendered as text',await evaluate(`window.fixtureXss===undefined&&!document.querySelector('#mem img')`));
  await click('[data-view="knowledge"]');await fill('knowledge-title','BROWSER KNOWLEDGE TEST');await fill('knowledge-source','Supplied browser test document');await fill('knowledge-content','Browser policy TEST FIXTURE ONLY');await submit('knowledge-form');await waitDOM(`document.querySelector('#knowledge-list [data-state="candidate"]')!==null`,'knowledge candidate');
  await fill('knowledge-query','policy');await submit('knowledge-search-form');await waitDOM(`document.getElementById('knowledge-results').textContent.includes('Không có Knowledge confirmed')`,'candidate excluded');check('knowledge candidate is excluded from retrieval',true);
  await click('#knowledge-list button');await waitDOM(`!!document.getElementById('knowledge-attestation')`,'knowledge review');await fill('knowledge-attestation','OWNER BROWSER TEST FIXTURE: checked supplied document');await submit('knowledge-review-form');await waitDOM(`document.querySelector('#knowledge-list [data-state="confirmed"]')!==null`,'knowledge confirmed');
  await submit('knowledge-search-form');await waitDOM(`document.getElementById('knowledge-results').textContent.includes('Browser policy TEST FIXTURE ONLY')`,'confirmed retrieval');check('owner confirmed knowledge retrieves actual source excerpt',true);
  check('provided source is never labeled fetched',await evaluate(`document.getElementById('knowledge-results').textContent.includes('provided_not_fetched')&&document.getElementById('knowledge-results').textContent.includes('owner_attestation')`));
  await click('[data-view="chat"]');await click('#sheet-settings summary');
  await fill('sheet-label','SEO SHEETS BROWSER FIXTURE');
  await fill('sheet-url','https://docs.google.com/spreadsheets/d/synthetic_sheets_browser_fixture/edit?gid=0');
  await fill('sheet-range','A1:B5');await submit('sheet-source-form');
  await waitDOM(`!!document.querySelector('#chat-sheet-options input')`,'saved project Sheets source');
  await click('#sheet-sources button');await waitDOM(`document.getElementById('sheet-preview').textContent.includes('Cần rà')`,'Sheets data preview');
  check('owner can save and preview a bounded Sheet source through the real local API with a Google fixture',true);
  await click('#chat-sheet-options input');await click('#plan-sheet-week');
  await waitDOM(`document.getElementById('chat-input').value.includes('kế hoạch SEO cho tuần mới')`,'weekly plan prompt');
  await submit('chat-form');
  await waitDOM(`document.getElementById('chat-messages').textContent.includes('SEO SHEETS MODEL FIXTURE')`,'Sheets AI plan fixture');
  check('weekly planning uses selected Sheet data and persists its source link',await evaluate(
    `document.querySelector('#chat-messages a')?.textContent.includes('SEO SHEETS BROWSER FIXTURE · A1:B5')`));
  await click('[data-view="ai-connections"]');
  check('AI connection methods and OpenClaw settings are visible without opening a dropdown',await evaluate(`
    [...document.querySelectorAll('#ai-mode input')].filter(input=>input.getClientRects().length===1).length===7&&
    !document.getElementById('go-openclaw-settings').hidden&&document.getElementById('ai-model-settings').hidden`));
  await click('#ai-mode [value="gemini_key"]');
  check('choosing a provider reveals its model form and credential setup without saving',await evaluate(`
    !document.getElementById('ai-model-settings').hidden&&
    !document.getElementById('ai-key-settings').hidden&&document.getElementById('ai-api-key').type==='password'&&
    document.getElementById('ai-saved-model').textContent.includes('Cấu hình từ launcher')&&
    document.getElementById('check-ai-connection').disabled`));
  await click('#ai-mode [value="vilao_key"]');
  await fill('ai-model','claude-opus-5');await submit('ai-connection-form');
  await waitDOM(`document.getElementById('ai-connection-status').dataset.state==='blocked'&&
    document.getElementById('ai-saved-model').textContent.includes('Vilao API key')&&
    document.getElementById('send-chat').disabled`,'Vilao configuration without key');
  check('owner can save Vilao model and Chat is blocked without a key',true);
  const testProviderKey=crypto.randomBytes(32).toString('base64url');
  await fill('ai-api-key',testProviderKey);await submit('ai-connection-form');
  await waitDOM(`document.getElementById('ai-connection-status').dataset.state==='configured_unverified'&&
    document.getElementById('ai-key-status').textContent.includes('Đã lưu khóa')`,'dashboard stores provider key');
  check('dashboard saves a test key without exposing it or invoking the remote provider',await evaluate(`
    document.getElementById('ai-api-key').value===''&&localStorage.length===0&&sessionStorage.length===0&&
    !document.body.textContent.includes(${JSON.stringify(testProviderKey)})`));
  const catalogFixture=async event=>{
    const frame=JSON.parse(event.data);
    if(frame.method!=='Fetch.requestPaused')return;
    await cdp('Fetch.fulfillRequest',{requestId:frame.params.requestId,responseCode:200,
      responseHeaders:[{name:'Content-Type',value:'application/json'}],
      body:Buffer.from(JSON.stringify({models:['claude-opus-5','fixture-vilao-alternate'],partial:false})).toString('base64')},frame.sessionId);
  };
  socket.addEventListener('message',catalogFixture);
  await cdp('Fetch.enable',{patterns:[{urlPattern:'*/api/ai-connections/models?*'}]},session);
  await click('#load-ai-models');
  await waitDOM("!document.getElementById('ai-catalog').hidden",'provider catalog fixture loaded');
  await evaluate(`document.getElementById('ai-model-picker').value='fixture-vilao-alternate';
    document.getElementById('ai-model-picker').dispatchEvent(new Event('change'))`);
  check('choosing a listed model waits for an explicit save',await evaluate(`
    document.getElementById('ai-model').value==='fixture-vilao-alternate'&&
    document.getElementById('ai-saved-model').textContent.includes('claude-opus-5')&&
    document.getElementById('check-ai-connection').disabled`));
  await cdp('Fetch.disable',{},session);
  socket.removeEventListener('message',catalogFixture);
  await click('#ai-mode [value="legacy"]');
  await submit('ai-connection-form');
  await waitDOM("!document.getElementById('check-ai-connection').disabled",'saved backend loopback fixture');
  await click('#check-ai-connection');
  await waitDOM("document.getElementById('ai-check-result').dataset.state==='verified'",'AI inference fixture verified through actual API');
  check('browser shows an actual local model fixture result next to its saved configuration',
    await evaluate("document.getElementById('ai-check-preview').textContent.includes('BROWSER TEST FIXTURE ONLY')"));
  await click('#ai-mode [value="chatgpt_oauth"]');
  await submit('ai-connection-form');
  await waitDOM(`!document.getElementById('start-ai-oauth').disabled&&
    document.getElementById('ai-saved-model').textContent.includes('ChatGPT OAuth')`,'ChatGPT OAuth saved without model');
  check('ChatGPT OAuth can be configured without a Model ID or an external authorization request',
    await evaluate(`document.getElementById('ai-model').value===''&&document.getElementById('open-ai-oauth').hidden`));
  await click('#ai-mode [value="vertex_oauth"]');
  await fill('ai-model','vertex-browser-fixture');await fill('ai-cloud-project','browser-cloud-fixture');await fill('ai-location','global');
  await submit('ai-connection-form');
  await waitDOM(`!document.getElementById('start-ai-oauth').disabled&&document.getElementById('ai-connection-status').dataset.state==='blocked'`,'Vertex OAuth selection persists and is blocked');
  check('saved Vertex configuration does not imply authorization',true);
  await click('#start-ai-oauth');await waitDOM(`!document.getElementById('open-ai-oauth').hidden`,'local PKCE link');
  check('OAuth start renders a separate safe Google authorization link without opening it',await evaluate(`(()=>{const a=document.getElementById('open-ai-oauth');const url=new URL(a.href);return url.origin==='https://accounts.google.com'&&url.searchParams.get('code_challenge_method')==='S256'&&a.target==='_blank'&&a.rel.includes('noreferrer');})()`));
  await evaluate('window.confirm=()=>true');
  await click('#disconnect-ai-connection');
  await waitDOM(`document.getElementById('ai-connection-status').dataset.state==='disconnected'`,'disconnect OAuth configuration');
  check('disconnect clears OAuth link and leaves project disabled',await evaluate(`!document.getElementById('open-ai-oauth').hasAttribute('href')&&document.querySelector('#ai-mode [value="disabled"]').checked`));
  const oldRuntimeFixture=async event=>{
    const frame=JSON.parse(event.data);
    if(frame.method!=='Fetch.requestPaused')return;
    const requestId=frame.params.requestId;
    const {body,base64Encoded}=await cdp('Fetch.getResponseBody',{requestId},frame.sessionId);
    const settings=JSON.parse(base64Encoded?Buffer.from(body,'base64').toString():body);
    delete settings.ai_connection.revision;
    await cdp('Fetch.fulfillRequest',{requestId,responseCode:200,
      responseHeaders:[{name:'Content-Type',value:'application/json'}],
      body:Buffer.from(JSON.stringify(settings)).toString('base64')},frame.sessionId);
  };
  socket.addEventListener('message',oldRuntimeFixture);
  await cdp('Fetch.enable',{patterns:[{urlPattern:'*/api/settings?*',requestStage:'Response'}]},session);
  await click('#refresh');
  await waitDOM("document.getElementById('ai-check-hint').textContent.includes('Mở lại launcher')",'front end detects earlier backend');
  check('updated settings display a restart hint while an older backend is running',true);
  await cdp('Fetch.disable',{},session);
  socket.removeEventListener('message',oldRuntimeFixture);
  await click('#refresh');
  await waitDOM("!document.getElementById('ai-check-hint').textContent.includes('Mở lại launcher')",'current backend restored');
  await cdp('Emulation.setDeviceMetricsOverride',{width:375,height:812,deviceScaleFactor:1,mobile:true},session);check('mobile viewport has no horizontal overflow',await evaluate(`document.documentElement.scrollWidth<=window.innerWidth`));
  await click('#go-openclaw-settings');
  check('AI connection page opens the existing OpenClaw settings',await evaluate(`!document.getElementById('view-settings').hidden&&
    document.activeElement.id==='openclaw-heading'`));
  check('OpenClaw inventory needs a bound agent and suitable token',await evaluate(`
    document.getElementById('refresh-openclaw-inventory').disabled&&
    document.getElementById('openclaw-inventory-status').textContent.includes('Chưa gán agent')`));
  await waitDOM(`!document.getElementById('run-knowledge-tool-check').disabled`,'native tool registry loaded');
  await click('[data-tool-id="knowledge.read"] summary');
  check('Knowledge catalog displays the versioned input and output contract',await evaluate(`(()=>{
    const card=document.querySelector('[data-tool-id="knowledge.read"]');
    const schemas=JSON.parse(card.querySelector('pre').textContent);
    return card.querySelector('details').open && /SHA-256 [a-f0-9]{64}/.test(card.textContent)
      && schemas.input.required.includes('query') && schemas.output.required.includes('match_count');
  })()`));
  await fill('knowledge-tool-query','policy');
  await submit('knowledge-tool-check');
  await waitDOM(`document.getElementById('knowledge-tool-result').textContent.includes('1 tài liệu')`,'Knowledge tool receipt');
  check('owner checks the native Knowledge tool against confirmed fixture evidence',true);
  const newProject=await evaluate(`Number(document.getElementById('project').value)`);
  const selectProject=id=>evaluate(`(()=>{const picker=document.getElementById('project');
    picker.value=${JSON.stringify(String(id))};picker.dispatchEvent(new Event('change'));})()`);
  await selectProject(project);
  await waitDOM(`document.getElementById('tools-admin').dataset.project===${JSON.stringify(String(project))}&&
    document.getElementById('knowledge-tool-result').textContent.includes('Chưa chạy')`,'tools reload on project change');
  await waitDOM(`document.getElementById('mcp-status').textContent.includes('Bật quyền')`,'MCP defaults to disabled');
  check('MCP catalog remains unavailable until owner enables its project permission',await evaluate(`document.getElementById('read-mcp-catalog').disabled`));
  await click('[data-tool-id="mcp.read"] button');
  await waitDOM(`!document.getElementById('read-mcp-catalog').disabled`,'MCP project permission active');
  await click('#read-mcp-catalog');
  await waitDOM(`document.getElementById('mcp-catalog').textContent.includes('read_fixture_summary')&&
    !document.getElementById('check-mcp-tool').disabled`,'MCP catalog from loopback server');
  await click('#check-mcp-tool');
  await waitDOM(`document.getElementById('mcp-output').textContent.includes('MCP BROWSER FIXTURE')`,'MCP tool result');
  check('owner calls the approved MCP fixture once and its output renders as text',mcpCalls===1&&await evaluate(`
    !document.getElementById('mcp-output').querySelector('img')&&!window.mcpXss`));
  await selectProject(newProject);
  await waitDOM(`document.getElementById('tools-admin').dataset.project===${JSON.stringify(String(newProject))}&&
    document.getElementById('knowledge-tool-result').textContent.includes('1 tài liệu')`,'scoped tool receipt restored');
  check('tool check receipt stays with the selected project',true);
  await waitDOM(`document.getElementById('mcp-status').textContent.includes('Chưa cấu hình')`,'MCP is not assigned to other project');
  check('switching project clears MCP result and blocks the unconfigured project',await evaluate(`
    document.getElementById('mcp-output').hidden&&document.getElementById('read-mcp-catalog').disabled`));
  if(openClawFixture){
    const gatewayUrl=env.OPENCLAW_GATEWAY_URL;
    await click('[data-view="settings"]');
    await fill('openclaw-url',gatewayUrl);
    await fill('openclaw-token','wrong-openclaw-browser-fixture-token');
    await submit('openclaw-probe-form');
    await waitDOM(`document.getElementById('openclaw-probe-result').textContent==='Chưa kết nối được Gateway.'`,'wrong Gateway token');
    check('OpenClaw rejects a wrong Gateway token and clears the password input',await evaluate(`document.getElementById('openclaw-token').value===''`));
    await submit('openclaw-probe-form');
    await waitDOM(`document.getElementById('openclaw-probe-result').textContent.includes('giao thức 4')`,'authenticated Gateway probe');
    check('owner UI verifies authenticated stock OpenClaw Gateway WebSocket',true);
    await fill('openclaw-agent','main');await fill('openclaw-model','fixture/o03');await fill('openclaw-cap',64);
    await click('#openclaw-attest');await click('#openclaw-enabled');await submit('openclaw-form');
    await waitDOM(`document.getElementById('openclaw-status').textContent.includes('Đang bật')`,'OpenClaw owner opt-in');
    await click('[data-view="chat"]');await fill('chat-input','O03 BROWSER FIXTURE CHAT');await submit('chat-form');
    await waitDOM(`document.getElementById('chat-messages').textContent.includes('OPENCLAW O03 MODEL FIXTURE')`,'OpenClaw fixture response rendered');
    check('browser Chat uses stock Gateway and renders labeled local model fixture',true);
    const scoped='?project_id='+newProject;
    const sessions=await(await fetch(base+'/api/openclaw/sessions'+scoped,{headers:auth})).json();
    const run=sessions[0].id;
    const checked=await(await fetch(base+'/api/openclaw/sessions/'+run+'/reconcile'+scoped,{method:'POST',headers:auth})).json();
    check('stock Gateway exact-run receipt reconciles real fixture token counters',checked.gateway_completed===true&&checked.usage.completion_tokens===7);
    const wrongProject=await fetch(base+'/api/openclaw/sessions/'+run+'/history?project_id='+project,{headers:auth});
    check('OpenClaw history rejects the wrong project before Gateway access',wrongProject.status===404);
    await click('[data-view="overview"]');await fill('request','O03 BROWSER FIXTURE draft');
    await submit('task-form');await waitDOM(`document.querySelector('#tasks .task-card')!==null`,'OpenClaw draft task');
    await taskDetail();await clickDetail('Đưa vào hàng đợi');
    await waitDOM(`document.querySelector('#task-detail [data-state="queued"]')!==null`,'OpenClaw queued job');
    await tick();await click('[data-view="tasks"]');await taskDetail();
    await waitDOM(`document.getElementById('task-detail').textContent.includes('OPENCLAW O03 MODEL FIXTURE')`,'OpenClaw queued draft rendered');
    check('existing Agent queue runs through stock Gateway and renders review draft',true);
    const slow=fetch(base+'/api/openclaw/chat'+scoped,{method:'POST',headers:{...auth,'Idempotency-Key':crypto.randomUUID()},
      body:JSON.stringify({message:'SLOW O03 FIXTURE'})});
    let active;
    await waitUntil(async()=>{
      const runs=await(await fetch(base+'/api/openclaw/sessions'+scoped,{headers:auth})).json();
      active=runs.find(row=>row.task_id===null&&row.status==='dispatched');
      return !!active;
    },'cancellable real Gateway run');
    await waitUntil(async()=>{
      const result=await fetch(base+'/api/openclaw/sessions/'+active.id+'/cancel'+scoped,{method:'POST',headers:auth});
      return (await result.json()).status==='cancelled';
    },'Gateway confirmed chat abort');
    check('stock Gateway confirms abort and the waiting Chat call installs no reply',(await slow).status!==200);
    await click('[data-view="settings"]');
    await waitDOM("!document.getElementById('openclaw-agent-form').hidden",'owner Gateway agent management');
    const createAgent=async name=>{
      await fill('managed-agent-name',name);await fill('managed-agent-model','fixture/o03');
      await click('#managed-agent-attest');await submit('openclaw-agent-form');
      await waitDOM(`[...document.querySelectorAll('#openclaw-agents [data-agent-id]')].
        some(card=>card.querySelector('strong').textContent===${JSON.stringify(name)}&&
          card.textContent.includes('Gateway đã xác nhận'))&&
        !document.getElementById('save-managed-agent').disabled`,'managed Gateway agent confirmed');
    };
    const agentButton=async (name,label)=>{
      await evaluate(`[...document.querySelectorAll('#openclaw-agents [data-agent-id]')].
        find(card=>card.querySelector('strong').textContent===${JSON.stringify(name)})?.
        querySelectorAll('button').forEach(button=>{if(button.textContent===${JSON.stringify(label)})button.click();})`);
    };
    await createAgent('O04 Gateway Agent Fixture');
    await agentButton('O04 Gateway Agent Fixture','Kiểm tra agent trên Gateway');
    await waitDOM("document.getElementById('openclaw-agents').textContent.includes('Tên và model khớp trên Gateway.')",'stock Gateway list confirms managed agent');
    check('owner creates a managed agent and reads its live config via the stock Gateway',true);
    const managedId=await evaluate("document.querySelector('#openclaw-agents [data-agent-id]').dataset.agentId");
    const outside=await fetch(base+'/api/openclaw/managed-agents/'+managedId+'?project_id='+project,{headers:auth});
    check('managed Gateway agent stays isolated to its owning project',outside.status===404);
    await agentButton('O04 Gateway Agent Fixture','Sửa agent');
    await fill('managed-agent-name','O04 Updated Agent Fixture');await click('#managed-agent-attest');
    await submit('openclaw-agent-form');
    await waitDOM("document.getElementById('openclaw-agents').textContent.includes('O04 Updated Agent Fixture')",'managed Gateway agent edited');
    await agentButton('O04 Updated Agent Fixture','Kiểm tra agent trên Gateway');
    await waitDOM("document.getElementById('openclaw-agents').textContent.includes('Tên và model khớp trên Gateway.')",'stock Gateway confirms agent update');
    check('owner updates the Gateway agent name and verifies actual Gateway state',true);
    await agentButton('O04 Updated Agent Fixture','Điền vào cấu hình');
    await click('#openclaw-attest');await submit('openclaw-form');
    await waitDOM("document.getElementById('openclaw-agents').textContent.includes('Đang cấp cho Chat và bản nháp')",'explicit managed agent binding');
    await click('#refresh-openclaw-inventory');
    await waitDOM(`document.getElementById('openclaw-inventory-status').textContent.includes(${JSON.stringify(managedId)})`,
      'stock Gateway inventory matches managed agent');
    check('stock Gateway renders the project agent inventory as read-only',await evaluate(`
      !!document.querySelector('#openclaw-inventory li')&&
      !document.getElementById('openclaw-inventory').textContent.includes('không cung cấp danh mục')&&
      document.getElementById('openclaw-inventory-status').textContent.includes('Chỉ đọc danh mục')`));
    await click('[data-view="chat"]');await fill('chat-input','O04 MANAGED AGENT CHAT FIXTURE');await submit('chat-form');
    await waitDOM(`document.getElementById('chat-messages').textContent.split('OPENCLAW O03 MODEL FIXTURE').length>=3`,'stock managed agent answers Chat');
    check('owner explicitly binds a managed agent to existing Chat and gets the stock Gateway fixture reply',true);
    await click('[data-view="settings"]');
    await createAgent('O04 Deletable Agent Fixture');
    await evaluate('window.confirm=()=>true');
    await agentButton('O04 Deletable Agent Fixture','Xóa agent');
    await waitDOM("!document.getElementById('openclaw-agents').textContent.includes('O04 Deletable Agent Fixture')",'stock Gateway agent deletion confirmed');
    check('owner deletes an unused managed Gateway agent and the roster refreshes',true);
  }
  const credential=await(await fetch(base+`/api/projects/${newProject}/credentials`,{method:'POST',headers:auth,body:JSON.stringify({label:'BROWSER TEST ONLY',role:'reader'})})).json();
  const readerHeaders={Authorization:'Bearer '+credential.token,'Content-Type':'application/json'};
  check('reader API allows own project',(await fetch(base+'/api/tasks?project_id='+newProject,{headers:readerHeaders})).status===200);
  check('reader API hides other projects',(await fetch(base+'/api/tasks?project_id='+project,{headers:readerHeaders})).status===404);
  check('reader API rejects writes',(await fetch(base+'/api/tasks',{
    method:'POST',headers:readerHeaders,body:JSON.stringify({project_id:newProject,request:'Forbidden test fixture'})
  })).status===403);
  await click('#logout');await fill('token',credential.token);await submit('login-form');await waitDOM(`!document.getElementById('workspace').hidden`,'reader login');
  check('reader sees one project and owner actions disabled',await evaluate(`document.getElementById('project').options.length===1&&document.getElementById('add-task').disabled&&document.getElementById('add-run-task').disabled&&document.getElementById('send-chat').disabled&&document.getElementById('clear-chat').disabled&&document.getElementById('worker-tick').disabled&&document.getElementById('add-project').disabled&&document.getElementById('run-system-check').disabled`));
  check('reader cannot start workflows, run the SEO skill or change bridge controls',await evaluate(`document.getElementById('start-workflow').disabled&&document.getElementById('run-seo-audit').disabled&&document.getElementById('bridge-start').disabled`));
  check('reader cannot manage or select Google Sheet sources',await evaluate(`document.getElementById('sheet-settings').hidden&&document.getElementById('chat-sheet-context').hidden`));
  check('reader cannot edit AI connections, enter a key or start OAuth',await evaluate(`document.getElementById('ai-mode').disabled&&document.getElementById('ai-key-settings').hidden&&document.getElementById('start-ai-oauth').hidden&&document.getElementById('disconnect-ai-connection').disabled`));
  check('reader cannot view managed Gateway agents',await evaluate("document.getElementById('openclaw-admin').hidden")&&
    (await fetch(base+'/api/openclaw/managed-agents?project_id='+newProject,{
      headers:{Authorization:'Bearer '+credential.token}
    })).status===403);
  check('reader cannot manage the project tool registry',await evaluate("document.getElementById('tools-admin').hidden"));
  await fetch(base+`/api/projects/${newProject}/credentials/${credential.id}`,{method:'DELETE',headers:auth});await click('#refresh');await waitDOM(`document.getElementById('workspace').hidden&&!document.getElementById('login').hidden`,'revoked credential logout');check('revocation clears private UI state',await evaluate(`document.getElementById('project').options.length===0&&!document.getElementById('mem').textContent.includes('BROWSER TEST <img')`));
  check('revoked reader API returns 401',(await fetch(base+'/api/projects',{headers:readerHeaders})).status===401);
  const editorResponse=await fetch(base+`/api/projects/${newProject}/credentials`,{
    method:'POST',headers:auth,body:JSON.stringify({label:'BROWSER EDITOR FIXTURE',role:'editor'})
  });
  if(!editorResponse.ok)throw Error('Cannot issue editor fixture');
  const editor=await editorResponse.json();
  const editorHeaders={Authorization:'Bearer '+editor.token,'Content-Type':'application/json'};
  await fill('token',editor.token);
  await submit('login-form');
  await waitDOM(`!document.getElementById('workspace').hidden&&!document.getElementById('add-task').disabled`,'editor login');
  check('editor UI lists only assigned project and disables project creation',await evaluate(`
    document.getElementById('project').options.length===1&&
    Number(document.getElementById('project').value)===${newProject}&&document.getElementById('add-project').disabled`));
  await click('[data-view="overview"]');
  const draftText='BROWSER EDITOR FIXTURE '+crypto.randomUUID();
  await fill('request',draftText);
  await click('#add-task');
  await waitDOM(`document.getElementById('tasks').textContent.includes(${JSON.stringify(draftText)})`,'editor task rendered');
  const tasksFor=async id=>(await fetch(base+'/api/tasks?project_id='+id,{headers:auth})).json();
  const draft=(await tasksFor(newProject)).find(item=>item.request===draftText);
  check('owner sees pending task created by editor in UI',draft?.status==='pending');
  check('editor cannot approve own task',(await fetch(base+`/api/tasks/${draft.id}/review?project_id=${newProject}`,{
    method:'POST',headers:editorHeaders,body:JSON.stringify({action:'approve'})
  })).status===403);
  check('editor cannot write to another project',(await fetch(base+'/api/tasks',{
    method:'POST',headers:editorHeaders,body:JSON.stringify({project_id:project,request:draftText})
  })).status===404);
  check('denied operations leave both projects unchanged',
    (await tasksFor(newProject)).some(item=>item.id===draft.id&&item.status==='pending')&&
    !(await tasksFor(project)).some(item=>item.request===draftText));
  await fetch(base+`/api/projects/${newProject}/credentials/${editor.id}`,{method:'DELETE',headers:auth});
  check('revoked editor cannot create tasks',(await fetch(base+'/api/tasks',{
    method:'POST',headers:editorHeaders,body:JSON.stringify({project_id:newProject,request:draftText})
  })).status===401);
  await click('#refresh');
  await waitDOM(`document.getElementById('workspace').hidden&&!document.getElementById('login').hidden`,'editor logout');
  const scope='Actual installed browser/Uvicorn with isolated databases. Models, OAuth, Google Sheets, MCP and coding submission use test fixtures.'+
    (openClawFixture?' Stock OpenClaw Gateway 2026.12.2 used a labeled local model fixture.':'');
  const report={timestamp_utc:new Date().toISOString(),scope,browser:path.basename(browserPath),passed:checks.length,checks};
  const reportName=openClawFixture?'openclaw-o03-browser.json':'browser-smoke.json';
  if(!playwrightMode)fs.writeFileSync(path.join(root,'docs','reports',reportName),JSON.stringify(report,null,2)+'\n');
  console.log('PASS: '+checks.length+' actual browser checks; model explicitly a fixture');
}
async function cleanup(){
  if(socket?.readyState===WebSocket.OPEN){try{if(!playwrightMode)await cdp('Browser.close');}catch{}socket.close();}
  if(socket?.readyState===WebSocket.CONNECTING)socket.close();
  if(playwrightMode)browser?.stdin.end();
  if(browser?.pid&&browser.exitCode===null&&browser.signalCode===null){await Promise.race([new Promise(resolve=>browser.once('exit',resolve)),delay(3000)]);if(browser.exitCode===null&&browser.signalCode===null)browser.kill();}
  browser?.stderr.destroy();
  if(server&&server.exitCode===null){server.kill();await Promise.race([new Promise(resolve=>server.once('exit',resolve)),delay(3000)]);}
  if(modelServer)await new Promise(resolve=>modelServer.close(resolve));
  if(mcpServer)await new Promise(resolve=>mcpServer.close(resolve));
  const resolved=path.resolve(temp);if(!resolved.startsWith(path.resolve(dataRoot)+path.sep))throw Error('Unsafe cleanup path rejected');
  try{fs.rmSync(resolved,{recursive:true,force:true,maxRetries:20,retryDelay:100});}catch{console.error('Test temp directory retained for manual cleanup; no private production data was used.');}
}
main().then(cleanup).catch(async error=>{console.error(error.message);console.error('Completed checks: '+JSON.stringify(checks));if(session&&socket?.readyState===WebSocket.OPEN){try{const diagnostics=await evaluate(`({url:location.href,title:document.title,readyState:document.readyState,hasConnect:!!document.getElementById('connect'),page:document.getElementById('page-title')?.textContent,error:document.getElementById('error')?.textContent})`);console.error(JSON.stringify(diagnostics));}catch{}}await cleanup();process.exitCode=1;});
