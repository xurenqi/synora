"use strict";
// Offline acceptance of Microsoft's programmatic MCP with controlled routes.
// All fixture URLs are synthetic; the service has no host network.
const {chromium}=require("playwright");
const {createConnection}=require("@playwright/mcp");
const assert=require("node:assert/strict");
const BASE="https://fixture.example";
const TARGET=BASE+"/index.html";
const SCRIPT=BASE+"/dynamic.js";
function permitted(url,method,type){
  if(method!=="GET"||typeof url!=="string"||url.length>1200)return false;
  try{
    const u=new URL(url);
    if(u.origin!==BASE||u.username||u.password||u.search||u.hash||u.pathname.includes("%"))return false;
    return (url===TARGET&&type==="document")||(url===SCRIPT&&type==="script");
  }catch{return false;}
}
async function main(){
  if(process.getuid()===0)throw Error("unprivileged worker required");
  const start=performance.now();
  const browser=await chromium.launch({channel:"chrome",headless:true,chromiumSandbox:true,timeout:12000});
  let server,transport;
  const seen={allowed:0,denied:0,post:0,crossOrigin:0};
  try{
    const ctx=await browser.newContext({serviceWorkers:"block",acceptDownloads:false});
    await ctx.routeWebSocket("**/*",ws=>ws.close());
    await ctx.route("**/*",async route=>{
      const r=route.request(),url=r.url(),method=r.method(),type=r.resourceType();
      if(!permitted(url,method,type)||seen.allowed>=4){
        seen.denied++;
        if(method!=="GET")seen.post++;
        if(!url.startsWith(BASE+"/"))seen.crossOrigin++;
        return route.abort("blockedbyclient");
      }
      seen.allowed++;
      const html='<!doctype html><title>Controlled route fixture</title><main id="result">Initial text</main><script src="/dynamic.js"></script>';
      const js='document.getElementById("result").textContent="Broker dynamic fixture rendered";'+
        'Promise.allSettled([fetch("/write",{method:"POST",body:"fixture"}),fetch("https://other.example/read")]).then(()=>{document.title="Requests settled";});';
      return route.fulfill({status:200,contentType:type==="document"?"text/html; charset=utf-8":"application/javascript; charset=utf-8",body:type==="document"?html:js,
        headers:{"cache-control":"no-store"}});
    });
    // This context is already isolated by browser.newContext(). The embedded
    // SimpleBrowser uses contexts()[0] and does not support creating another.
    server=await createConnection({browser:{isolated:false},imageResponses:"omit",noWebmcp:true},async()=>ctx);
    // MCP SDK-compatible in-process transport. Never exposes arbitrary tool calls.
    const pending=new Map();
    transport={
      async start(){},
      async send(msg){if(pending.has(msg.id)){const cb=pending.get(msg.id);pending.delete(msg.id);cb(msg);}},
      async close(){this.onclose?.();}
    };
    await server.connect(transport);
    let id=0;
    const rpc=(method,params)=>new Promise((resolve,reject)=>{
      const ident=++id;
      const timer=setTimeout(()=>{pending.delete(ident);reject(Error("MCP timeout"));},8000);
      pending.set(ident,msg=>{clearTimeout(timer);if(msg.error)reject(Error("MCP error "+msg.error.code));else resolve(msg.result);});
      transport.onmessage({jsonrpc:"2.0",id:ident,method,params});
    });
    const init=await rpc("initialize",{protocolVersion:"2025-03-26",capabilities:{},clientInfo:{name:"SynoraRestrictedProbe",version:"1"}});
    assert.equal(init.serverInfo.name,"api"); // Programmatic MCP server identity in pinned 0.0.86.
    assert.equal(init.protocolVersion,"2025-03-26");
    transport.onmessage({jsonrpc:"2.0",method:"notifications/initialized"});
    const discovered=await rpc("tools/list",{});
    for(const name of ["browser_navigate","browser_snapshot","browser_close"])
      assert(discovered.tools.some(x=>x.name===name),"required MCP tool missing: "+name);
    async function call(name,args){
      const result=await rpc("tools/call",{name,arguments:args});
      if(result.isError)throw Error(name+" failed: "+JSON.stringify(result.content).slice(0,400));
      return (result.content||[]).filter(x=>x.type==="text").map(x=>x.text).join("\n");
    }
    await call("browser_navigate",{url:TARGET});
    const snapshot=await call("browser_snapshot",{});
    assert(snapshot.includes("Broker dynamic fixture rendered"),"dynamic content missing");
    assert.equal(seen.allowed,2);
    assert(seen.post>=1,"POST rejection not observed");
    assert(seen.crossOrigin>=1,"cross-origin rejection not observed");
    await call("browser_close",{});
    console.log("CONTROLLED_ROUTE_OK",JSON.stringify(seen),((performance.now()-start)/1000).toFixed(2),"seconds");
  }finally{
    if(server)await server.close();
    await browser.close();
  }
}
main().catch(e=>{console.error(e.name,e.message.slice(0,500));process.exitCode=1;});
