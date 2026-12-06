"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const {chromium}=require("playwright");
async function main(){
 const html=fs.readFileSync(process.argv[2],"utf8");
 const begin=html.indexOf("// BEGIN STATIC SVG PREVIEW");
 const end=html.indexOf("// END STATIC SVG PREVIEW");
 assert(begin>=0&&end>begin);
 const source=html.slice(begin,end);
 const browser=await chromium.launch({channel:"chrome",headless:true,chromiumSandbox:true,timeout:12000});
 try{
  const ctx=await browser.newContext({serviceWorkers:"block",acceptDownloads:false});
  await ctx.route("**/*",route=>route.abort());
  await ctx.routeWebSocket("**/*",ws=>ws.close());
  const page=await ctx.newPage();
  await page.setContent('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:; connect-src \'self\'; base-uri \'none\'"><div id="test"></div>');
  await page.addScriptTag({content:source});
  const valid='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180"><defs><linearGradient id="g"><stop offset="0%" stop-color="#fff"/><stop offset="100%" stop-color="#abc"/></linearGradient></defs><rect width="320" height="180" fill="url(#g)"/><text x="20" y="40">SVG 预览</text></svg>';
  const result=await page.evaluate(async(svg)=>{
   const body=document.getElementById("test");
   const fenced=s=>'\x60\x60\x60svg\n'+s+'\n\x60\x60\x60';
   renderMessage(body,'前言\n'+fenced(svg)+'\n后记',true);
   const img=body.querySelector('img');
   if(!img)throw Error("preview absent");
   await img.decode();
   const ok=img.naturalWidth===320&&img.naturalHeight===180&&body.querySelector('pre').textContent===svg&&body.textContent.includes('前言')&&body.textContent.includes('后记')&&!body.querySelector('svg');
   // Real canvas export, with an embedded raster icon and intercepted download.
   const icon='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aBf0AAAAASUVORK5CYII=';
   const exportSvg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180"><rect width="320" height="180" fill="#090b10"/><image width="40" height="40" href="data:image/png;base64,'+icon+'"/></svg>';
   renderMessage(body,exportSvg,true);
   const button=body.querySelector('.svg-export-bar button');
   let blob=null,filename='';
   const originalURL=URL.createObjectURL,originalClick=HTMLAnchorElement.prototype.click;
   try{
    URL.createObjectURL=b=>{blob=b;return originalURL.call(URL,b);};
    HTMLAnchorElement.prototype.click=function(){filename=this.download;};
    await downloadSvgPng(body.querySelector('img'),button,body.querySelector('[role="status"]'));
    if(!blob||blob.type!=='image/png'||!filename.endsWith('.png')||button.disabled)throw Error('PNG export failed');
    const bytes=new DataView(await blob.arrayBuffer());
    if(bytes.getUint32(0)!==0x89504e47||bytes.getUint32(16)!==640||bytes.getUint32(20)!==360)throw Error('PNG dimensions');
   }finally{URL.createObjectURL=originalURL;HTMLAnchorElement.prototype.click=originalClick;}
   const invalid=[
    '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
    '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><div xmlns="http://www.w3.org/1999/xhtml">bad</div></foreignObject></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.org/private"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="url(https://example.org/test)"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><style>@import "https://example.org/a"</style></svg>',
    '<!DOCTYPE svg [<!ENTITY x "unsafe">]><svg>&x;</svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(https://example.org/private)"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><use href="https://example.org/test.svg#x"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><filter id="x"><feGaussianBlur stdDeviation="99999"/></filter></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><g id="x"><use href="#x"/></g></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 999999999 1"/>',
    '<svg xmlns="http://www.w3.org/2000/svg"><path></svg>'
   ];
   for(const bad of invalid){renderMessage(body,fenced(bad),true);if(body.querySelector('img')||body.textContent!==fenced(bad))throw Error("unsafe markup was previewed");}
   const extended='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 400"><style>.body {fill: #e8eef8; stroke: #9fb0c4; stroke-width: 2;} text {font-size: 18px;}</style><defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0 L8 4 L0 8 Z" fill="#557799"/></marker><filter id="soft" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="2"/></filter><symbol id="dot" viewBox="0 0 20 20"><circle cx="10" cy="10" r="8"/></symbol></defs><ellipse class="body" cx="320" cy="270" rx="85" ry="70"/><circle class="body" cx="330" cy="120" r="58" style="fill:#ffffff;stroke:#9fb0c4"/><path d="M292 75 Q280 40 300 30 Q308 55 310 72Z" fill="#e6edf6"/><circle cx="308" cy="115" r="9" fill="#3a4a5c"/><circle cx="352" cy="115" r="9" fill="#3a4a5c"/><path d="M322 132 Q330 140 338 132" stroke="#8fa1b6" fill="none"/><line x1="100" y1="220" x2="200" y2="220" marker-end="url(#arrow)"/><use href="#dot" x="400" y="260" width="20" height="20"/><circle cx="430" cy="200" r="8" fill="#abc" filter="url(#soft)"/><text x="20" y="50">银白小龙</text></svg>';
   const formats=[
    svg,
    '说明\n'+svg+'\n结束',
    '\x60\x60\x60xml\n<?xml version="1.0" encoding="UTF-8"?>\n'+svg+'\n\x60\x60\x60',
    '\x60\x60\x60html\n'+svg+'\n\x60\x60\x60',
    '\x60\x60\x60\n'+svg+'\n\x60\x60\x60',
    '~~~svg\n'+svg+'\n~~~',
    extended,
    '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><svg x="10" y="10" width="100" height="100"><circle cx="20" cy="20" r="10"/></svg></svg>',
    '<?xml version="1.0"?>\n'+svg
   ];
   for(const item of formats){
    renderMessage(body,item,true);
    const pic=body.querySelector('img');
    if(!pic)throw Error("valid format was not previewed: "+item.slice(0,70));
    await pic.decode();
    if(!pic.naturalWidth||!pic.naturalHeight)throw Error("invalid image size");
   }
   const codeExample='\x60\x60\x60javascript\nconst s = "'+svg+'";\n\x60\x60\x60';
   renderMessage(body,codeExample,true);
   if(body.querySelector('img')||body.textContent!==codeExample)throw Error("other code block changed");
   renderMessage(body,fenced(svg),false);
   if(body.querySelector('img')||body.textContent!==fenced(svg))throw Error("user text changed");
   renderMessage(body,'normal <b>text</b>',true);
   if(body.querySelector('b')||body.textContent!=='normal <b>text</b>')throw Error("ordinary text changed");
   renderMessage(body,Array(4).fill(fenced(svg)).join('\n\n'),true);
   if(body.querySelectorAll('img').length!==3)throw Error("preview count limit");
   return {valid:ok,rejected:invalid.length,compatibleFormats:formats.length,userText:true,ordinaryText:true,previewLimit:true};
  },valid);
  assert(result.valid);
  console.log("SVG_PREVIEW_OK "+JSON.stringify(result));
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
