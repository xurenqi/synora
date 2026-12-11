// Read-only, synthetic graph export from both actual MA implementations.
import fs from 'node:fs';
import {PersistentHybridMA} from '../../../rebuild/ma_runtime/persistent_ma.mjs';
import {configureMACues, maSignals} from '../../../rebuild/ma_runtime/dsh_ma.mjs';
import {project} from '../concept_labels/project_labels.mjs';
import {couplingPacket} from './coupling_packet.mjs';

const p=JSON.parse(fs.readFileSync(0,'utf8'));
const old=new PersistentHybridMA(p.snapshot), tagged=project(p.snapshot,p.active);
function packet(m){configureMACues([['__joint__',[]],['',[]]]);return couplingPacket(m,'__joint__','',p.day)}
const base=packet(old), expanded=packet(tagged);
const cases=p.cases.map(c=>{
 const visible=new Set(c.visible);
 function rank(m,cues){
  configureMACues([['__joint__',cues],['',[]]]);
  const rows=maSignals(m.rows,'__joint__','',p.day,30,m.index).filter(r=>!visible.has(r.id));
  return Object.fromEntries(['B','A','P'].map(k=>[k,rows.filter(r=>r[k]>0).sort((a,b)=>b[k]-a[k]||a.id.localeCompare(b.id)).map(r=>r.id)]));
 }
 return {...c,old:rank(old,c.cues),expanded:rank(tagged,[...new Set([...c.cues,...c.seeds.filter(x=>x.mapped&&x.node.startsWith('@label:')).map(x=>x.node)])])};
});
process.stdout.write(JSON.stringify({base,expanded,cases}));
