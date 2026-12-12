const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const crypto=require('node:crypto');
const html=fs.readFileSync(__dirname+'/index.html','utf8');
const script=html.split('<script>')[1].split('</script>')[0];
new vm.Script(script);
function harness(){
 const nodes=new Map(),requests=[],storage=new Map(),events={};
 function node(){return {value:'',checked:false,hidden:false,children:[],dataset:{},textContent:'',style:{},append(...v){this.children.push(...v);},replaceChildren(...v){this.children=v;},querySelector(){return null;},focus(){},remove(){}};}
 function get(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);}
 get('provider').value='enabled';
 const ctx=vm.createContext({document:{getElementById:get,createElement:node},window:{addEventListener:(k,v)=>events[k]=v},sessionStorage:{setItem:(k,v)=>storage.set(k,v),getItem:k=>storage.get(k)??null},crypto:{randomUUID:crypto.randomUUID},Date,console,requests});
 const prefix=script.slice(0,script.indexOf('const canManage='));
 const controls=script.slice(script.indexOf('function controls()'),script.indexOf('const input='));
 const queue=script.slice(script.indexOf('// Page-local FIFO.'),script.indexOf('let cognitionData='));
 const stubs=[
 "const canManage=true,adminView=false,input=$('text');",
 "let quoteDraft=null,visibleMessages=[],liveEpoch=0,historyRows=[];",
 "const messageKey=m=>m.turn+':'+m.role;",
 "function status(s){$('status').textContent=s;}",
 "function clearQuote(){quoteDraft=null;$('reply-draft').hidden=true;}",
 "function resizeInput(){controls();}",
 "function smallButton(label,action){return {label,action};}",
 "function bubble(){return {dataset:{},querySelector(){return null;}};}",
 "function liveObservation(){}",
 "function api(path,body){return new Promise((resolve,reject)=>requests.push({body,resolve,reject}));}",
 "async function history(){return historyRows;}"
 ].join('\n');
 vm.runInContext(prefix+'\n'+controls+'\n'+stubs+'\n'+queue,ctx);
 const run=s=>vm.runInContext(s,ctx);
 const flush=()=>new Promise(resolve=>setImmediate(resolve));
 function select(id){run('current='+JSON.stringify(id)+';restoreWeb(current);controls()');}
 function toggle(on){get('web-allowed').checked=on;get('web-allowed').onchange();}
 function submit(s){get('text').value=s;get('form').onsubmit({preventDefault(){}});}
 return {get,requests,run,flush,select,toggle,submit,events};
}
test('FIFO waits for previous completion; draft clears immediately and web consent remains',async()=>{
 const h=harness();h.select('s');h.toggle(true);
 h.submit('first');assert.equal(h.get('text').value,'');assert.equal(h.requests.length,1);assert.equal(h.requests[0].body.web_allowed,true);
 h.submit('second');h.submit('third');assert.equal(h.requests.length,1);assert.equal(h.run('followups.length'),2);assert.equal(h.get('text').value,'');
 h.requests[0].resolve({state:'done'});await h.flush();assert.equal(h.requests.length,2);assert.equal(h.requests[1].body.text,'second');
 h.requests[1].resolve({state:'done'});await h.flush();assert.equal(h.requests[2].body.text,'third');assert.equal(h.requests[2].body.web_allowed,true);
 h.requests[2].resolve({state:'done'});await h.flush();assert.equal(h.run('busy'),false);assert.equal(h.get('web-allowed').checked,true);
});
test('session opt-in is isolated; closing it revokes waiting requests',async()=>{
 const h=harness();h.select('one');h.toggle(true);h.select('two');assert.equal(h.get('web-allowed').checked,false);h.select('one');assert.equal(h.get('web-allowed').checked,true);
 h.submit('active');h.submit('waiting');h.toggle(false);h.toggle(true);
 h.requests[0].resolve({state:'done'});await h.flush();assert.equal(h.requests[1].body.web_allowed,false);h.requests[1].resolve({state:'done'});await h.flush();
});
test('uncertain request preserves newer draft and pauses without resending',async()=>{
 const h=harness();h.select('s');h.submit('first');h.submit('second');h.get('text').value='new draft';
 h.requests[0].reject(Error('offline'));await h.flush();assert.equal(h.requests.length,1);assert.equal(h.get('text').value,'new draft');assert.equal(h.run('recovery.text'),'first');assert.equal(h.run('queuePaused'),true);
 assert.equal(h.run('followups[0].text'),'second');assert.equal(h.run('composerLocked()'),true);
});
test('uncertain restores empty draft; confirmed history avoids duplicate resend',async()=>{
 const h=harness();h.select('s');h.submit('first');h.submit('next');
 h.requests[0].resolve({state:'uncertain'});await h.flush();assert.equal(h.get('text').value,'first');assert.equal(h.run('queuePaused'),true);assert.equal(h.requests.length,1);
 const k=harness();k.select('s');k.submit('first');k.submit('next');k.run('historyRows=[{id:requests[0].body.id,state:"done"}]');k.requests[0].reject(Error('connection dropped'));await k.flush();assert.equal(k.requests.length,2);assert.equal(k.requests[1].body.text,'next');k.requests[1].resolve({state:'done'});await k.flush();
});
test('queue bounded and unsent text remains in input at limit',()=>{
 const h=harness();h.select('s');h.submit('active');for(let i=0;i<8;i++)h.submit('queued '+i);h.submit('overflow');
 assert.equal(h.requests.length,1);assert.equal(h.run('followups.length'),8);assert.equal(h.get('text').value,'overflow');assert.equal(h.get('send').disabled,true);
});

test('thinking mode is frozen per queued message',async()=>{
 const h=harness();h.select('s');h.submit('first');assert.equal(h.requests[0].body.provider,'DeepSeek');assert.equal(h.requests[0].body.thinking,'enabled');
 h.get('provider').value='disabled';h.submit('second');h.get('provider').value='enabled';
 h.requests[0].resolve({state:'done'});await h.flush();assert.equal(h.requests[1].body.thinking,'disabled');h.requests[1].resolve({state:'done'});await h.flush();
});
