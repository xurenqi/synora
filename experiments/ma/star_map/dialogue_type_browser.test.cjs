const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const pageHtml=fs.readFileSync('rebuild/star_map.html','utf8').replace('/* STAR_MAP_RENDERER */',fs.readFileSync('rebuild/ma_runtime/star_map.mjs','utf8'));
const graph={mode:'dialogue_type',status:'ready',total_nodes:4,activation_status:'not_recorded',activation:[],
 nodes:[{id:'type:回忆',label:'回忆',kind:'dialogue_type',current_user:true,weight:5},
 {id:'type:偏好',label:'偏好',kind:'dialogue_type',weight:3},
 {id:'type:推测',label:'推测',kind:'dialogue_type',weight:2},
 {id:'word:orange',label:'橘子',kind:'type_word',weight:2}],
 edges:[{source:'type:回忆',target:'type:偏好',kind:'type_feedback',weight:.4,signed_bonus:.04,qwen_mass:1,directed:true},
 {source:'type:回忆',target:'type:推测',kind:'type_feedback',weight:.3,signed_bonus:-.03,qwen_mass:0,directed:true},
 {source:'type:回忆',target:'word:orange',kind:'type_word_observation',weight:.5,source_count:2,directed:false}]};
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox']});
 try{
  for(const [name,cfg] of [['desktop',{viewport:{width:1280,height:800}}],['mobile',{viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}]]){
   const context=await browser.newContext(cfg);
   const page=await context.newPage(),errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   await page.route('http://star.test/**',route=>{
    const url=new URL(route.request().url());
    if(url.pathname==='/api/star-map')return route.fulfill({json:url.searchParams.get('mode')==='dialogue_type'?graph:{status:'empty'}});
    if(url.pathname==='/star-map')return route.fulfill({contentType:'text/html',body:pageHtml.replace('<body>','<body data-personal="true">')});
    return route.fulfill({status:404});
   });
   await page.goto('http://star.test/star-map');
   await page.locator('#status').filter({hasText:'当前没有可显示'}).waitFor();
   await page.locator('#mode').selectOption('dialogue_type');
   await page.locator('#status').filter({hasText:'对话类型'}).waitFor();
   await page.waitForFunction(()=>Number(document.querySelector('#map').dataset.nodeCount)===4);
   assert.equal(await page.locator('#pulse').isDisabled(),true);
   assert.equal(await page.locator('#map').getAttribute('data-simulation'),'off');
   assert(await page.evaluate(()=>view.edges.some(e=>e.positiveType)&&view.edges.some(e=>e.negativeType)&&view.edges.some(e=>e.typeWord)));
   assert((await page.locator('#legendKind').innerText()).includes('紫色类型节点'));
   await page.locator('#nodeSelect').selectOption('type:回忆');
   assert(await page.locator('#relationDetails').evaluate(e=>e.open));
   const details=await page.locator('#relations').innerText();
   assert(details.includes('正向反馈')&&details.includes('负向反馈')&&details.includes('同消息共现'));
   await page.locator('#nodeSelect').selectOption('word:orange');
   assert((await page.locator('#selected').innerText()).includes('橘子'));
   await page.locator('#mode').selectOption('concept');
   await page.locator('#status').filter({hasText:'当前没有可显示'}).waitFor();
   assert.equal(await page.locator('#nodeSelect option').count(),0);
   assert.deepEqual(errors,[]);
   console.log('TYPE_STAR_MAP_BROWSER_PASS',name);
   await context.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
