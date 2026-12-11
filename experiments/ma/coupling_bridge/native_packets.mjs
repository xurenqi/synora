// Synthetic-only native MA feature adapter for the existing Python ranker.
import fs from 'node:fs';
import {PersistentHybridMA} from '../../../rebuild/ma_runtime/persistent_ma.mjs';
import {configureMACues, maSignals} from '../../../rebuild/ma_runtime/dsh_ma.mjs';
import {project} from '../concept_labels/project_labels.mjs';
import {couplingPacket} from './coupling_packet.mjs';
const p=JSON.parse(fs.readFileSync(0,'utf8'));
const base=new PersistentHybridMA(p.snapshot), tagged=project(p.snapshot,p.active);
const id=r=>r+':user';
function graph(m){configureMACues([['__joint__',[]],['',[]]]);return couplingPacket(m,'__joint__','',p.day)}
function raw(m,c,expanded){
 const cues=[...new Set([...c.cues,...(expanded?c.seeds.filter(x=>x.mapped&&x.node.startsWith('@label:')).map(x=>x.node):[])])];
 configureMACues([['__joint__',cues],['',[]]]);
 const all=maSignals(m.rows,'__joint__','',p.day,30,m.index),visible=new Set(c.visible);
 const order=(rows,k)=>rows.filter(x=>x[k]>1e-12).sort((a,b)=>b[k]-a[k]||id(a.id).localeCompare(id(b.id)));
 const pools=Object.fromEntries(['B','A','G','P'].map(k=>[k,order(all.filter(x=>!visible.has(x.id)),k).slice(0,20).map(x=>({id:id(x.id),score:x[k],B:x.B,A:x.A,G:x.G,P:x.P,direct:x.direct,via:x.via,day:x.day}))]));
 return {retentions:{},previousCues:[[]],cuesByRow:Object.fromEntries(m.rows.map((r,i)=>[id(r.id),m.index.words[i]])),results:[{qid:String(c.id),cues,groundingA:order(all,'A').slice(0,1).map(x=>({score:x.A,day:x.day})),pools}]};
}
process.stdout.write(JSON.stringify({base:graph(base),expanded:graph(tagged),cases:p.cases.map(c=>({...c,raw_base:raw(base,c,false),raw_tagged:raw(tagged,c,true)}))}));
