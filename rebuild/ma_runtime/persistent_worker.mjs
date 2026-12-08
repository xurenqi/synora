import fs from 'node:fs';
import {PersistentHybridMA} from './persistent_ma.mjs';
const input=fs.readFileSync(0,'utf8');
if(input.length>32*1024*1024)throw Error('oversized request');
const p=JSON.parse(input);let m=new PersistentHybridMA(p.state??null);
let changed=false,result;
switch(p.op){
 case 'sync': {
  if(!Array.isArray(p.events)||p.events.length>256)throw Error('invalid history window');
  const normalized=p.events.map(({id,text,parent='',day=0})=>({id,text,parent,day}));
  const same=(a,b)=>a.id===b.id&&a.text===b.text&&a.parent===b.parent&&a.day===b.day;
  const prefix=m.rows.length<=normalized.length&&m.rows.every((row,i)=>same(row,normalized[i]));
  const previous=m.rows.length;
  if(!prefix)m=new PersistentHybridMA();
  let added=0;
  for(const row of normalized.slice(prefix?previous:0))if(m.observe(row))added++;
  changed=!prefix||added>0;
  result={...m.stats(),sync:!prefix?'rebuild':added?'append':'unchanged',added};
  if(typeof p.query==='string'){
   const saved=m.ratings;
   if(Array.isArray(p.ratings)){
    m.ratings=[];
    for(const row of p.ratings)m.feedback(p.query,'',row.ref,row.rating);
   }
   try{
    const view=m.inspect(p.query,'',{day:p.day,mode:'A',limit:20});
    result.candidates=view.ma.map(r=>({ref:r.id,score:r.adjusted,gain:r.G}));
    result.appliedRatings=Array.isArray(p.ratings)?p.ratings.length:0;
   }finally{m.ratings=saved;}
  }
  break;
 }
 case 'observe':
  if(!Array.isArray(p.events)||p.events.length>256)throw Error('invalid batch');
  {let added=0;for(const row of p.events)if(m.observe(row))added++;
   changed=added>0;result={added,...m.stats()};}break;
 case 'feedback':{
  const old=JSON.stringify(m.ratings);m.feedback(p.query,p.context,p.ref,p.rating);
  changed=old!==JSON.stringify(m.ratings);result=m.stats();break;}
 case 'confirm':
  changed=m.confirmUse(p.ref,p.receipt);result={confirmed:changed,...m.stats()};break;
 case 'inspect':
  result=m.inspect(p.query,p.context,{day:p.day??m.stats().latestDay,now:p.now??Date.now(),limit:p.limit??8,mode:p.mode??'P'});break;
 case 'stats':result=m.stats();break;
 default:throw Error('unsupported operation');
}
process.stdout.write(JSON.stringify({changed,result,state:changed?m.snapshot():null}));
