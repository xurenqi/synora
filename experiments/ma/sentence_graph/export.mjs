import fs from 'node:fs';
import {PersistentHybridMA} from '../../../rebuild/ma_runtime/persistent_ma.mjs';
import {configureMACues} from '../../../rebuild/ma_runtime/dsh_ma.mjs';
import {couplingPacket} from '../coupling_bridge/coupling_packet.mjs';
const p=JSON.parse(fs.readFileSync(0,'utf8')), ma=new PersistentHybridMA(p.snapshot);
configureMACues([['__query__',[]],['',[]]]);
const graph=couplingPacket(ma,'__query__','',p.day);
const seeds=p.queries.map(q=>{configureMACues([['__query__',q.cues],['',[]]]);return couplingPacket(ma,'__query__','',p.day).seeds});
console.log(JSON.stringify({graph,seeds}));
