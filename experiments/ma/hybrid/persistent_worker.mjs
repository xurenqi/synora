import fs from 'node:fs';
import {PersistentHybridMA} from './persistent_ma.mjs';
const input=fs.readFileSync(0,'utf8');
if(input.length>32*1024*1024)throw Error('oversized request');
const p=JSON.parse(input),m=new PersistentHybridMA(p.state??null);
let changed=false,result;
switch(p.op){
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
