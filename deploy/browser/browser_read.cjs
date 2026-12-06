"use strict";
// A single independent browser session; all HTTP resources supplied by the local caller.
const {chromium}=require("playwright");
const {createConnection}=require("@playwright/mcp");
const readline=require("node:readline");
const rl=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
const lines=rl[Symbol.asyncIterator]();
function send(v){process.stdout.write(JSON.stringify(v)+"\n");}
async function read(){const r=await lines.next();if(r.done||r.value.length>550000)throw Error("broker unavailable");return JSON.parse(r.value);}
async function main(){
  const target=(await read()).url;
  const u=new URL(target);
  if(u.protocol!=="https:"||u.username||u.password||u.search||u.hash||u.port||target.length>1000)throw Error("invalid target");
  const browser=await chromium.launch({channel:"chrome",headless:true,chromiumSandbox:true,timeout:6000});
  let server;
  try{
    const ctx=await browser.newContext({serviceWorkers:"block",acceptDownloads:false,userAgent:"SynoraPublicReader/1.0"});
    await ctx.routeWebSocket("**/*",ws=>ws.close());
    let count=0,queue=Promise.resolve(),failed=false;
    await ctx.route("**/*",route=>{
      const r=route.request(),kind=r.resourceType(),url=r.url();
      if(failed||r.method()!=="GET"||r.redirectedFrom()||
         !["document","script","xhr","fetch"].includes(kind)||
         (r.isNavigationRequest()&&url!==target)||new URL(url).origin!==u.origin||++count>12)
        return route.abort("blockedbyclient");
      const task=queue.then(async()=>{
        try{
          send({type:"fetch",url,kind});
          const a=await read();
          if(a.type!=="resource"||typeof a.body!=="string"||typeof a.mime!=="string")throw Error("resource denied");
          const body=Buffer.from(a.body,"base64");
          if(body.length>384000)throw Error("resource too large");
          await route.fulfill({status:200,contentType:a.mime,body,headers:{"cache-control":"no-store"}});
        }catch{failed=true;await route.abort("blockedbyclient").catch(()=>{});}
      });
      queue=task.catch(()=>{failed=true;});
      return task;
    });
    server=await createConnection({browser:{isolated:false},imageResponses:"omit",noWebmcp:true},async()=>ctx);
    const pending=new Map();
    const transport={async start(){},async send(m){const f=pending.get(m.id);if(f){pending.delete(m.id);f(m);}},async close(){this.onclose?.();}};
    await server.connect(transport);
    let id=0;
    const rpc=(method,params)=>new Promise((resolve,reject)=>{
      const n=++id,t=setTimeout(()=>{pending.delete(n);reject(Error("MCP deadline"));},8000);
      pending.set(n,m=>{clearTimeout(t);m.error?reject(Error("MCP error")):resolve(m.result);});
      transport.onmessage({jsonrpc:"2.0",id:n,method,params});
    });
    const init=await rpc("initialize",{protocolVersion:"2025-03-26",capabilities:{},clientInfo:{name:"SynoraBrowser",version:"1"}});
    if(init.serverInfo.name!=="api")throw Error("unexpected MCP server");
    transport.onmessage({jsonrpc:"2.0",method:"notifications/initialized"});
    async function call(name,args){
      const r=await rpc("tools/call",{name,arguments:args});
      if(r.isError)throw Error("MCP tool unavailable");
      return (r.content||[]).filter(x=>x.type==="text").map(x=>x.text).join("\n");
    }
    await call("browser_navigate",{url:target});
    const snap=await call("browser_snapshot",{});
    if(failed||ctx.pages().length!==1||ctx.pages()[0].url()!==target)throw Error("incomplete page");
    const match=snap.match(/### (?:Snapshot|Page Snapshot)\s*\n([\s\S]*)/i);
    if(!match)throw Error("snapshot missing");
    const text=match[1].split(/\n### /)[0].replace(/^\s*\x60{3}(?:yaml)?\s*|\s*\x60{3}\s*$/g,"").trim();
    if(!text||/captcha|access denied|verify (?:that )?you are human|just a moment|人机验证|访问受限/i.test(text.slice(0,500)))throw Error("page unavailable");
    await call("browser_close",{});
    send({type:"result",text:text.slice(0,1600)});
  }finally{if(server)await server.close();await browser.close();}
}
main().catch(()=>{send({type:"error"});process.exitCode=1;}).finally(()=>rl.close());
