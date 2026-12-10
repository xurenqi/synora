const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const base='http://127.0.0.1:18769';
(async()=>{
 const server=spawn('python',['rebuild/tests/star_map_web_fixture.py'],{env:{...process.env,PYTHONPATH:process.cwd()},stdio:['ignore','pipe','inherit']});
 let browser;
 try {
  await new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>reject(Error('fixture startup timeout')),10000);
   server.stdout.on('data',b=>{if(b.toString().includes('READY')){clearTimeout(timer);resolve()}});
   server.once('exit',code=>{clearTimeout(timer);reject(Error('fixture exited '+code))});
  });
  browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox']});
  for(const [name,cfg] of [['desktop',{viewport:{width:1280,height:800}}],['mobile',{viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}]]){
   const context=await browser.newContext({...cfg,extraHTTPHeaders:{'X-Fixture-Identity':'a'}});
   const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
   const res=await page.goto(base+'/admin/star-map');assert.equal(res.status(),200);assert.equal(res.headers()['cache-control'],'no-store');
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('概念星图'));
   assert.equal(await page.locator('#mode').inputValue(),'concept');
   const words=await page.locator('#nodeSelect option').allTextContents();
   assert(words.includes('橘子'));assert(words.includes('水果'));assert(!words.includes('钢琴'));assert(!words.includes('我喜'));
   assert(await page.locator('#groupSelect option').count()>=2);
   await page.locator('#groupSelect').selectOption({index:1});
   const chosen=await page.locator('#groupSelect').inputValue();
   await page.waitForFunction(id=>document.querySelector('#map').dataset.center===id,chosen);
   await page.locator('#edgeKind').selectOption('cooccurrence');
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('概念星图'));
   assert.equal(await page.locator('#edgeKind').inputValue(),'cooccurrence');
   await page.locator('#mode').selectOption('semantic');
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('语义候选'));
   assert.equal(await page.locator('#mode').inputValue(),'semantic');
   const concepts=await page.locator('#nodeSelect option').allTextContents();
   assert.deepEqual(concepts.sort(),['我','橘子','水果'].sort());
   await page.locator('#nodeSelect').selectOption({label:'橘子'});
   assert((await page.locator('#relations').innerText()).includes('橘子 — 属于 → 水果'));
   assert((await page.locator('#legendKind').innerText()).includes('非置信度'));
   await page.locator('#mode').selectOption('raw');
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('近期索引'));
   await page.waitForFunction(()=>Number(document.querySelector('#map').dataset.nodeCount)>0);
   const labels=await page.locator('#nodeSelect option').allTextContents();assert(labels.includes('orange'));assert(!labels.includes('guitar'));
   await page.locator('#nodeSelect').selectOption({label:'orange'});
   assert((await page.locator('#relations').innerText()).includes('orange → fruit'));
   assert((await page.locator('#activation').innerText()).includes('不生成模拟动画'));
   assert.equal(await page.locator('#low').getAttribute('aria-pressed'),String(name==='mobile'));
   await page.locator('#more').click();await page.locator('#reset').click();
   await page.locator('#refresh').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('近期索引'));
   // Real embedded page, session boundary, scope icon and switching.
   await page.goto(base+'/admin/star-map?embed=1&session='+'c'.repeat(32));
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('概念星图'));
   assert.equal(await page.locator('#scopeText').textContent(),'当前会话');
   const icon=await page.locator('#scopeIcon').getAttribute('d');
   const local=await page.locator('#nodeSelect option').allTextContents();
   assert(local.includes('灯塔'));assert(!local.includes('橘子'));
   await page.locator('#scope').click();
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('概念星图'));
   assert.equal(await page.locator('#scopeText').textContent(),'全局记忆');
   assert.notEqual(await page.locator('#scopeIcon').getAttribute('d'),icon);
   assert((await page.locator('#nodeSelect option').allTextContents()).includes('橘子'));
   await page.locator('#scope').click();
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('概念星图'));
   await page.locator('#mode').selectOption('raw');
   await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('会话特征重算'));
   assert(!(await page.locator('#nodeSelect option').allTextContents()).includes('orange'));
   // Test actual chat message button with synthetic session/history API only.
   await page.route('**/api/sessions',route=>route.fulfill({json:{sessions:[{id:'c'.repeat(32),title:'星图测试'}],providers:['DeepSeek'],ma_available:true,web_available:false}}));
   await page.route('**/api/history/*',route=>route.fulfill({json:[{id:'c1',prompt:'灯塔 海鸥',answer:'收到',state:'done',provider:'DeepSeek',created:Date.now()/1000}]}));
   await page.goto(base+'/');
   await page.waitForFunction(()=>Array.isArray(sessions)&&sessions.length===1);
   await page.evaluate(()=>selectSession('c'.repeat(32)));
   const entry=page.getByRole('button',{name:'记忆星图',exact:true}).first();
   await entry.waitFor({state:'visible'});
   await entry.click();
   assert(await page.locator('#chat-star-dialog').isVisible());
   const frame=page.frameLocator('#chat-star-frame');
   await frame.locator('#scopeText').waitFor({state:'visible'});
   assert.equal(await frame.locator('#scopeText').textContent(),'当前会话');
   await page.locator('#chat-star-close').click();
   assert(!(await page.locator('#chat-star-dialog').isVisible()));
   assert.deepEqual(errors,[]);
   console.log(JSON.stringify({name,labels,errors}));
   await context.close();
  }
  // Ordinary friend chat has the same public star-map entry, not admin access.
  const friendContext=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,extraHTTPHeaders:{'X-Fixture-Identity':'guest'}});
  const friendPage=await friendContext.newPage(),friendErrors=[];
  friendPage.on('pageerror',e=>friendErrors.push(e.message));
  await friendPage.route('**/api/sessions',route=>route.fulfill({json:{sessions:[{id:'c'.repeat(32),title:'朋友星图'}],providers:['DeepSeek'],ma_active:true,web_available:false}}));
  await friendPage.route('**/api/history/*',route=>route.fulfill({json:[{id:'c1',prompt:'灯塔 海鸥',answer:'收到',state:'done',provider:'DeepSeek',created:Date.now()/1000}]}));
  await friendPage.goto(base+'/');
  await friendPage.waitForFunction(()=>Array.isArray(sessions)&&sessions.length===1);
  await friendPage.evaluate(()=>selectSession('c'.repeat(32)));
  const friendEntry=friendPage.getByRole('button',{name:'记忆星图',exact:true}).first();
  await friendEntry.click();
  const f=friendPage.frameLocator('#chat-star-frame');
  await f.locator('#scopeText').waitFor({state:'visible'});
  assert.equal(await f.locator('#scopeText').textContent(),'当前会话');
  assert.equal(await f.locator('#mode option[value="raw"]').count(),0);
  await f.locator('#status').filter({hasText:'概念星图'}).waitFor();
  assert((await f.locator('#nodeSelect option').allTextContents()).includes('灯塔'));
  assert(!(await f.locator('#nodeSelect option').allTextContents()).includes('橘子'));
  await f.locator('#scope').click();
  await f.locator('#status').filter({hasText:'概念星图'}).waitFor();
  assert.equal(await f.locator('#scopeText').textContent(),'全局记忆');
  assert((await f.locator('#nodeSelect option').allTextContents()).includes('橘子'));
  assert((await f.locator('#scopeNote').innerText()).includes('2/2 个会话'));
  assert.equal((await friendContext.request.get(base+'/admin/star-map')).status(),403);
  assert.deepEqual(friendErrors,[]);
  await friendContext.close();
  for(const [identity,code] of [['',401],['guest',403]]){
   const context=await browser.newContext({extraHTTPHeaders:{'X-Fixture-Identity':identity}});
   for(const path of ['/admin/star-map','/api/ma/star-map']){const res=await context.request.get(base+path);assert.equal(res.status(),code);}
   await context.close();
  }
  const context=await browser.newContext({extraHTTPHeaders:{'X-Fixture-Identity':'b'}});
  const page=await context.newPage();await page.goto(base+'/admin/star-map');
  await page.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('概念星图'));
  const words=await page.locator('#nodeSelect option').allTextContents();assert(words.includes('钢琴'));assert(!words.includes('橘子'));
  await page.locator('#mode').selectOption('raw');
  await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('记忆已变化'));
  assert.equal(await page.locator('#nodeSelect option').count(),0);
  assert.equal(await page.locator('#more').isDisabled(),true);
  await context.close();
  console.log('anonymous, guest, stale index: PASS');
 }finally{if(browser)await browser.close();server.kill();await once(server,'exit').catch(()=>{});}
})().catch(e=>{console.error(e);process.exitCode=1});
