const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const pageHtml=fs.readFileSync('rebuild/index.html','utf8').replace('<body>','<body data-admin="true" data-view="chat">');
const sid='a'.repeat(32),first='b'.repeat(32),second='c'.repeat(32),third='d'.repeat(32),otherSid='e'.repeat(32),archivedTurn='f'.repeat(32);
const raw='synthetic <img src=x onerror=alert(1)>\n'+('Long explanation of test conditions.\n'.repeat(100));
const rows=[
 {id:first,provider:'DeepSeek',prompt:'test',answer:'Final answer only',state:'done',created:1700000000,reasoning_content:raw,answer_summary:'fallback'},
 {id:second,provider:'DeepSeek',prompt:'ordinary',answer:'Ordinary answer',state:'done',created:1700000001},
 {id:third,provider:'DeepSeek',prompt:'summary',answer:'Summary answer',state:'done',created:1700000002,answer_summary:'Existing public summary'}
];
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox']});
 try{
  for(const [name,cfg] of [['desktop',{viewport:{width:1280,height:800}}],['mobile',{viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}]]){
   const context=await browser.newContext(cfg),page=await context.newPage(),errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   let savedSettings={DeepSeek:{enabled:true,configured:true,model:'fixture',thinking:'enabled',native_mode:'independent'},Qwen:{enabled:true,configured:true,model:'fixture-q',endpoint:'https://example.test'}},settingsPosts=[];
   await page.route('http://chat.test/**',route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/')return route.fulfill({contentType:'text/html',body:pageHtml});
    if(path==='/api/settings'){
     if(route.request().method()==='POST'){
      const body=route.request().postDataJSON();settingsPosts.push(body);
      savedSettings={...savedSettings,[body.provider]:{...savedSettings[body.provider],thinking:body.thinking,native_mode:body.native_mode}};
     }
     return route.fulfill({json:savedSettings});
    }
    if(path==='/api/sessions')return route.fulfill({json:{sessions:[{id:sid,title:'Test',created:1700000000},{id:otherSid,title:'Source',created:1700000001}],deleted_sessions:[],providers:['DeepSeek'],thinking_default:'enabled',web_available:false,ma_available:false}});
    if(path==='/api/history/'+sid)return route.fulfill({json:rows});
    if(path==='/api/history/'+otherSid)return route.fulfill({json:[{id:second,provider:'DeepSeek',prompt:'原始证据',answer:'原文回复',state:'done',created:1700000001}]});
    if(path==='/api/cognition/ds-source/'+archivedTurn)return route.fulfill({json:{turn:archivedTurn,session:otherSid,created:1600000000,provider:'DeepSeek',prompt:'百轮之前的原文',answer:'归档回答',available:true}});
    if(path==='/api/cognition/ds-notes'){
     const source={session:otherSid,turn:second,created:1700000001,provider:'DeepSeek',available:true};
     const history=[{revision:2,body:'项目第二阶段',active:1,source,created:1700000002},{revision:1,body:'项目第一阶段',active:1,source:{...source,turn:archivedTurn,created:1600000000},created:1700000001}];
     return route.fulfill({json:{records:[{...history[0],id:first,layer:'L2',created_at:1700000001,updated_at:1700000002,source_count:1,history}],tasks:[]}});
    }
    return route.fulfill({json:{},status:404});
   });
   await page.goto('http://chat.test/');
   await page.locator('.session-title[title="Test"]').waitFor({state:'attached'});
   await page.evaluate(id=>selectSession(id),sid);
   assert.equal(await page.locator('#provider').inputValue(),'enabled');
   assert.deepEqual(await page.locator('#provider option').allTextContents(),['思考开启','思考关闭']);
   await page.locator('#provider').selectOption('disabled');
   await page.evaluate(()=>load());
   assert.equal(await page.locator('#provider').inputValue(),'disabled');
   const fold=page.locator('.reasoning-fold'),body=fold.locator('div');
   assert.equal(await fold.count(),1);
   assert.equal(await fold.evaluate(e=>e.open),false);
   assert.equal(await fold.locator('summary').textContent(),'思考过程');
   assert.equal(await body.isVisible(),false);
   assert.equal(await page.locator('.answer-summary').count(),1);
   assert.equal(await body.locator('img').count(),0);
   assert.equal(await body.textContent(),raw);
   assert.equal(await page.locator('.bubble[data-turn="'+first+'"] .message-body').textContent(),'Final answer only');
   assert(await fold.locator('summary').evaluate(e=>e.getBoundingClientRect().height>=44));
   await fold.locator('summary').click();
   assert.equal(await fold.evaluate(e=>e.open),true);
   assert(await body.evaluate(e=>e.scrollHeight>e.clientHeight&&e.clientHeight<=360));
   await body.evaluate(e=>e.scrollTop=110);
   await page.evaluate(()=>history());
   assert.equal(await fold.evaluate(e=>e.open),true);
   assert(await body.evaluate(e=>e.scrollTop>0));
   await fold.locator('summary').click();
   assert.equal(await fold.evaluate(e=>e.open),false);
   assert.equal(await page.evaluate(()=>visibleMessages.some(m=>m.body.includes('synthetic'))),false);
   await page.evaluate(()=>{
    const node=bubble('DeepSeek','生成中…','ai pending');node.id='live-test';
    renderLiveReasoning(node,{state:'pending',live_reasoning:{slot:'rebuild-chat',text:'synthetic first',status:'pending'}});
   });
   const live=page.locator('#live-test .reasoning-fold');
   assert.equal(await live.evaluate(e=>e.open),true);
   assert.equal(await live.locator('div').isVisible(),true);
   await page.evaluate(()=>renderLiveReasoning(document.querySelector('#live-test'),{state:'pending',live_reasoning:{slot:'rebuild-chat',text:'synthetic first second',status:'pending'}}));
   assert.equal(await live.locator('div').textContent(),'synthetic first second');
   assert.equal(await live.evaluate(e=>e.open),true);
   assert.equal(await page.locator('#live-test .message-body').textContent(),'生成中…');
   await live.locator('summary').click();
   await page.evaluate(()=>renderLiveReasoning(document.querySelector('#live-test'),{state:'pending',live_reasoning:{slot:'rebuild-chat-final',text:'synthetic revision',status:'pending'}}));
   assert.equal(await live.evaluate(e=>e.open),false);
   assert.equal(await live.locator('div').textContent(),'synthetic revision');
   await page.evaluate(()=>renderLiveReasoning(document.querySelector('#live-test'),{state:'uncertain'}));
   assert.equal(await live.count(),0);
   // Browser consumes actual split UTF-8 NDJSON, before the terminal frame.
   await page.evaluate(async()=>{
    const node=document.querySelector('#live-test'),state={active:false,slot:null,text:''};
    const encoder=new TextEncoder(),stream=new ReadableStream({start(c){window.fixtureController=c;}});
    const result=readSendStream(new Response(stream),frame=>directReasoning(node,frame,state));
    window.fixtureResult=result;
    const raw=encoder.encode(JSON.stringify({type:'reasoning',slot:'rebuild-chat',reset:true,text:'第一段'})+'\n');
    window.fixtureController.enqueue(raw.slice(0,raw.length-5));
    window.fixtureController.enqueue(raw.slice(raw.length-5));
   });
   await page.locator('#live-test .reasoning-fold div').filter({hasText:'第一段'}).waitFor();
   assert.equal(await page.locator('#live-test .message-body').textContent(),'生成中…');
   await page.evaluate(()=>{
    const frame={type:'reasoning',slot:'rebuild-chat',reset:false,text:'第二段'};
    window.fixtureController.enqueue(new TextEncoder().encode(JSON.stringify(frame)+'\n'));
   });
   await page.locator('#live-test .reasoning-fold div').filter({hasText:'第一段第二段'}).waitFor();
   await page.evaluate(async()=>{
    window.fixtureController.enqueue(new TextEncoder().encode(JSON.stringify({type:'result',result:{state:'done',answer:'confirmed'}})+'\n'));
    window.fixtureController.close();if((await window.fixtureResult).answer!=='confirmed')throw Error('missing final');
   });
   // A long latest reply must return to the bottom after a manual collapse.
   await page.evaluate(()=>{
    const node=bubble('DeepSeek','Long reply line\n'.repeat(180),'ai',{role:'ai',reasoning:'Long thinking line\n'.repeat(100)});
    node.id='collapse-test';
    const box=node.querySelector('.reasoning-fold');box.open=true;
    box.querySelector('summary').scrollIntoView({block:'start'});
   });
   const newest=page.locator('#collapse-test .reasoning-fold');
   await newest.locator('summary').click();
   await page.waitForFunction(()=>{const m=document.getElementById('messages');return m.scrollHeight-m.clientHeight-m.scrollTop<5;});
   assert.equal(await newest.evaluate(e=>e.open),false);
   // Collapsing an older response must not jump to the newest reply.
   await page.evaluate(()=>{const box=document.querySelector('.reasoning-fold');box.open=true;box.querySelector('summary').scrollIntoView({block:'start'});});
   await fold.first().locator('summary').click();
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   assert(await page.evaluate(()=>{const m=document.getElementById('messages');return m.scrollHeight-m.clientHeight-m.scrollTop>100;}));
   // Settings switch must round-trip separately from the thinking toggle.
   await page.evaluate(()=>$('settings').onclick());
   const config=page.locator('#config');
   assert(await config.isVisible());
   assert.equal(await page.locator('#config-native-mode').inputValue(),'independent');
   await page.locator('#config-native-mode').selectOption('native');
   await page.locator('#config-form button.primary').click();
   await page.locator('#config-status').filter({hasText:'已保存'}).waitFor();
   assert.equal(settingsPosts.at(-1).native_mode,'native');
   assert.equal(settingsPosts.at(-1).thinking,'enabled');
   assert.equal(settingsPosts.at(-1).key,'');
   await page.locator('#config-close').click();
   await page.evaluate(()=>$('settings').onclick());
   assert.equal(await page.locator('#config-native-mode').inputValue(),'native');
   await page.locator('#config-native-mode').selectOption('independent');
   await page.locator('#config-form button.primary').click();
   await page.locator('#config-status').filter({hasText:'已保存'}).waitFor();
   assert.equal(settingsPosts.at(-1).native_mode,'independent');
   assert.equal(settingsPosts.at(-1).thinking,'enabled');
   await page.locator('#config-close').click();
   await page.evaluate(()=>{cognitionData={};cognitionTab='dsnotes';renderCognition();$('cognition-dialog').showModal();});
   const ledger=page.locator('#cognition-body');await ledger.getByText('项目第二阶段',{exact:true}).first().waitFor();
   await ledger.getByText('历史版本 · 2',{exact:true}).click();
   assert.equal(await ledger.locator('del').textContent(),'一');
   assert.equal(await ledger.locator('ins').textContent(),'二');
   await ledger.getByRole('button',{name:/跳转原文/}).first().click();
   await page.locator('.bubble.user .message-body').filter({hasText:'原始证据'}).waitFor();
   assert.equal(await page.evaluate(()=>current),otherSid);
   assert.equal(await page.locator('#cognition-dialog').evaluate(e=>e.open),false);
   await page.evaluate(()=>{$('cognition-dialog').showModal();});
   await ledger.getByRole('button',{name:/跳转原文/}).last().click();
   await ledger.getByText('百轮之前的原文',{exact:true}).waitFor();
   await ledger.getByRole('button',{name:'返回自主笔记'}).click();
   await ledger.getByText('项目第二阶段',{exact:true}).first().waitFor();
   // The actual layer tabs show the same settled DS records, independently
   // of the empty manual text editor. Switching tabs must not leak records.
   await page.evaluate(()=>{
    const item={source:'manual',revision:0,body:'',limit:4000,history:[]};
    cognitionData={manual:{L1:item,L2:item,temporary:item,needs:item},long_term:[],effective_long_term:[]};
    cognitionTab='L2';renderCognition();
   });
   const own=ledger.locator('[data-ds-layer="L2"]');
   await own.getByText('DS 自主参考记忆 · 1 条有效',{exact:true}).waitFor();
   assert.equal(await own.getByText('项目第二阶段',{exact:true}).count(),2);
   assert.equal(await ledger.locator('textarea').inputValue(),'');
   await own.getByText('历史版本 · 2',{exact:true}).click();
   assert.equal(await own.locator('del').textContent(),'一');
   assert.equal(await own.locator('ins').textContent(),'二');
   await own.getByRole('button',{name:/跳转原文/}).last().click();
   await ledger.getByText('百轮之前的原文',{exact:true}).waitFor();
   await ledger.getByRole('button',{name:'返回认知页面'}).click();
   await own.getByText('DS 自主参考记忆 · 1 条有效',{exact:true}).waitFor();
   for(const [name,layer,label] of [['L1 长期认知','L1','长期认知'],['临时认知','TEMP','临时认知'],['信息需求','NEEDS','信息需求']]){
    await page.locator('#cognition-tabs').getByRole('button',{name,exact:true}).click();
    await ledger.locator('[data-ds-layer="'+layer+'"]').getByText('DS 自主'+label+' · 0 条有效',{exact:true}).waitFor();
    assert.equal(await ledger.getByText('项目第二阶段',{exact:true}).count(),0);
   }
   await page.locator('#cognition-tabs').getByRole('button',{name:'L2 参考记忆',exact:true}).click();
   await own.getByText('DS 自主参考记忆 · 1 条有效',{exact:true}).waitFor();
   await page.locator('#cognition-close').click();
   assert.deepEqual(errors,[]);
   console.log('REASONING_FOLD_AND_DS_LEDGER_BROWSER_PASS',name);
   await context.close();
  }
  // Ordinary accounts can choose thinking per turn without gaining admin access.
  for(const viewport of [{width:1280,height:800},{width:390,height:844}]){
   const context=await browser.newContext({viewport}),page=await context.newPage();
   const guestHtml=fs.readFileSync('rebuild/index.html','utf8').replace('<body>','<body data-admin="false" data-view="chat">');
   await page.route('http://chat.test/**',route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/')return route.fulfill({contentType:'text/html',body:guestHtml});
    if(path==='/api/sessions')return route.fulfill({json:{sessions:[{id:sid,title:'Test',created:1700000000}],deleted_sessions:[],providers:['DeepSeek'],thinking_default:'disabled',web_available:false,ma_active:true}});
    if(path==='/api/history/'+sid)return route.fulfill({json:[rows[0],rows[2]]});
    return route.fulfill({json:{},status:404});
   });
   await page.goto('http://chat.test/');
   await page.locator('.session-title[title="Test"]').waitFor({state:'attached'});
   await page.evaluate(id=>selectSession(id),sid);
   const selector=page.locator('#provider');
   assert.equal(await selector.isVisible(),true);
   assert.equal(await selector.inputValue(),'disabled');
   await selector.selectOption('enabled');
   await page.evaluate(()=>load());
   assert.equal(await selector.inputValue(),'enabled');
   assert.equal(await page.locator('#admin-entry').isVisible(),false);
   assert.equal(await page.locator('.reasoning-fold').count(),1);
   await page.locator('.reasoning-fold summary').click();
   assert.equal(await page.locator('.reasoning-fold div').textContent(),raw);
   await page.evaluate(()=>{const node=bubble('DeepSeek','生成中…','ai pending');node.id='guest-live';directReasoning(node,{type:'reasoning',slot:'rebuild-chat',reset:true,text:'DS 实时测试'},{active:true,slot:null,text:''});});
   assert.equal(await page.locator('#guest-live .reasoning-fold div').textContent(),'DS 实时测试');
   await page.locator('.answer-summary summary').click();
   assert.equal(await page.locator('.answer-summary div').textContent(),'Existing public summary');
   await context.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
