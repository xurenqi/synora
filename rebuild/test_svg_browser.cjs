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
   const invalid=[
    '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
    '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><div xmlns="http://www.w3.org/1999/xhtml">bad</div></foreignObject></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.org/private"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="url(https://example.org/test)"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><style>@import "https://example.org/a"</style></svg>',
    '<!DOCTYPE svg [<!ENTITY x "unsafe">]><svg>&x;</svg>',
    '<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:red"/></svg>',
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 999999999 1"/>',
    '<svg xmlns="http://www.w3.org/2000/svg"><path></svg>'
   ];
   for(const bad of invalid){renderMessage(body,fenced(bad),true);if(body.querySelector('img')||body.textContent!==fenced(bad))throw Error("unsafe markup was previewed");}
   renderMessage(body,fenced(svg),false);
   if(body.querySelector('img')||body.textContent!==fenced(svg))throw Error("user text changed");
   renderMessage(body,'normal <b>text</b>',true);
   if(body.querySelector('b')||body.textContent!=='normal <b>text</b>')throw Error("ordinary text changed");
   renderMessage(body,Array(4).fill(fenced(svg)).join('\n\n'),true);
   if(body.querySelectorAll('img').length!==3)throw Error("preview count limit");
   return {valid:ok,rejected:invalid.length,userText:true,ordinaryText:true,previewLimit:true};
  },valid);
  assert(result.valid);
  console.log("SVG_PREVIEW_OK "+JSON.stringify(result));
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
