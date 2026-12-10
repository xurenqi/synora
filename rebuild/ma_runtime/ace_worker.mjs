import fs from 'node:fs';
import { HybridMA, configureMACues } from './dsh_ma.mjs';
function advise(packet){
 if(!packet||!Array.isArray(packet.events)||packet.events.length>256||typeof packet.query!=='string'||!Number.isFinite(packet.day))throw Error('invalid packet');
 configureMACues(packet.cues??null);
 const model=new HybridMA();for(const event of packet.events)model.observe(event);
 const result=model.inspect(packet.query,'',{day:packet.day,limit:20,mode:'A'});
 return {candidates:result.ma.map(row=>({ref:row.id,score:row.A,gain:row.G})),dsh:{direct:result.dshDirect.length,ripple:result.dshRipple.length}};
}
const input=fs.readFileSync(0,'utf8');
if(input.length>5000000)throw Error('oversized packet');
process.stdout.write(JSON.stringify(advise(JSON.parse(input))));
