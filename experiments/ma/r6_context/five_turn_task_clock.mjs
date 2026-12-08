// Synthetic timing contract; not production integration or SQLite.
function replay(){
let checks=0;const assert=(v,m)=>{if(!v)throw Error(m);checks++};
const rows=[],pending=[],records=new Map(),reviews=[],seen=new Set();
function roll(cut){for(const p of pending.filter(p=>p.turn<=cut&&!seen.has(p.turn))){if(p.op==="add")records.set(p.id,{rev:1,active:true,body:p.body});else{const r=records.get(p.id);if(!r?.active)continue;records.set(p.id,{rev:r.rev+1,active:p.op!=="delete",body:p.body??r.body})}seen.add(p.turn)}}
for(let t=1;t<=18;t++){roll(Math.max(0,t-6));const visible=rows.slice(-5).map(r=>r.t);assert(visible.length===Math.min(5,t-1),"window");rows.push({t,visible});if(t===1)pending.push({turn:t,op:"add",id:"x",body:"old"});if(t===4)pending.push({turn:t,op:"replace",id:"x",body:"new"});if(t===8)pending.push({turn:t,op:"delete",id:"x"});roll(Math.max(0,t-5));if(t===6)assert(records.get("x").body==="old","migration");if(t===9)assert(records.get("x").body==="new","replace");if(t===13)assert(!records.get("x").active,"delete");if(t%6===0){const w=rows.slice(-6);assert(w.length===6&&w.every(r=>r.visible.every(i=>i<r.t)),"causal review");reviews.push(w.map(r=>r.t))}roll(Math.max(0,t-5))}
assert(records.get("x").rev===3,"dedup");assert(rows.length===18,"raw retention");
return {checks,reviews,final:records.get("x"),rawTurns:rows.length,applied:seen.size}}
console.log(JSON.stringify(replay(),null,2));
// Actual isolated JS result:
// {"checks":26,"reviews":[[1,2,3,4,5,6],[7,8,9,10,11,12],[13,14,15,16,17,18]],"final":{"rev":3,"active":false,"body":"new"},"rawTurns":18,"applied":3}
