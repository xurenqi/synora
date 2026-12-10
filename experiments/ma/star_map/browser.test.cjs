// Test-only Chromium smoke; production has no browser dependency.
const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox']});
 try {
  for (const cfg of [{name:'desktop',viewport:{width:1280,height:800}},{name:'mobile',viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}]){
   const context=await browser.newContext(cfg);const page=await context.newPage();const errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   await page.goto(pathToFileURL(path.join(__dirname,'index.html')).href);
   const canvas=page.locator('#map');await page.waitForFunction(()=>Number(document.querySelector('#map').dataset.nodeCount)>0);
   assert.equal(await canvas.getAttribute('data-layout'),'spherical-3d');
   assert.equal(await canvas.getAttribute('data-center'),'root');
   const nonblank=await canvas.evaluate(c=>{const a=c.getContext('2d').getImageData(0,0,c.width,c.height).data;let n=0;for(let i=3;i<a.length;i+=4)if(a[i]>0)n++;return n});
   assert(nonblank>100);
   await page.locator('#low').click();assert.equal(await page.locator('#low').getAttribute('aria-pressed'),'true');
   await page.locator('#trace').click();assert.equal(await page.locator('#trace').getAttribute('aria-pressed'),'true');
   await page.locator('#more').click();await page.locator('#less').click();
   await page.locator('#zoomIn').click();await page.locator('#zoomOut').click();
   await page.waitForTimeout(700);
   const rotationBefore=await canvas.getAttribute('data-rotation'),box=await canvas.boundingBox();
   const x=box.x+box.width*.35,y=box.y+box.height*.4;
   if(cfg.isMobile){
    const cdp=await context.newCDPSession(page);
    await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});
    await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x+50,y:y+20}]});
    await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await cdp.detach();
   }else{
    await page.mouse.move(x,y);await page.mouse.down();await page.mouse.move(x+50,y+20,{steps:5});await page.mouse.up();
   }
   await page.waitForFunction(old=>document.querySelector('#map').dataset.rotation!==old,rotationBefore);
   await canvas.focus();await page.keyboard.press('ArrowRight');await page.locator('#reset').click();
   await page.waitForTimeout(700);
   assert.equal(await canvas.getAttribute('data-center'),'root');
   assert.deepEqual(errors,[]);
   console.log(JSON.stringify({profile:cfg.name,nodeCount:Number(await canvas.getAttribute('data-node-count')),canvasPixels:await canvas.evaluate(c=>c.width*c.height),nonblankPixels:nonblank,errors}));
   await context.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
