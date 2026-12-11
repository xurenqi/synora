import assert from 'node:assert/strict';
import {PersistentHybridMA} from '../../../rebuild/ma_runtime/persistent_ma.mjs';
import {configureMACues,maSignals,maIdf} from '../../../rebuild/ma_runtime/dsh_ma.mjs';
import {couplingPacket,projectCoupled} from './coupling_packet.mjs';
const ma=new PersistentHybridMA();
const events=[
 {id:'a',text:'synthetic alpha',parent:'',day:0},
 {id:'b',text:'synthetic beta',parent:'a',day:1},
 {id:'c',text:'synthetic gamma',parent:'b',day:2},
 {id:'d',text:'synthetic delta',parent:'c',day:3}];
configureMACues(events.map((r,i)=>[r.text,['common',['rare','bridge','relay','target'][i]]]).concat([['q',['common','rare']],['ctx',['rare']],['unknown',['absent']],['',[]]]));
for(const r of events)ma.observe(r);
const before=JSON.stringify(ma.snapshot());
const p=couplingPacket(ma,'q','ctx',3);
assert.equal(p.seeds.length,2);
assert.ok(p.seeds.find(s=>s.node==='rare').weight>p.seeds.find(s=>s.node==='common').weight);
assert.ok(Math.abs(p.seeds.reduce((s,x)=>s+x.weight,0)-1)<1e-12);
assert.equal(p.seeds.find(x=>x.node==='rare').idf,maIdf(4,ma.index.df,'rare'));
assert.equal(p.edges.find(e=>e.source==='rare'&&e.target==='bridge').weight,.7*[...ma.index.outgoing('rare',3)].find(([t])=>t==='bridge')[1]/(ma.index.countAt('rare',3)+2));
assert.ok(!p.edges.some(e=>e.source==='target'&&e.target==='relay'));
assert.equal(couplingPacket(ma,'unknown').seeds.length,0);
assert.deepEqual(couplingPacket(ma,'unknown').unknown,['absent']);
assert.throws(()=>couplingPacket(ma,'q','',2));
assert.equal(JSON.stringify(ma.snapshot()),before);
// Check exact two-step linear baseline using existing P projection.
let frontier=new Map(p.seeds.map(s=>[s.node,s.weight])),mass=new Map(frontier);
for(let t=0;t<2;t++){const next=new Map();for(const e of p.edges){const v=(frontier.get(e.source)||0)*e.weight;if(v>0)next.set(e.target,(next.get(e.target)||0)+v)}
 for(const [w,v] of next)mass.set(w,(mass.get(w)||0)+v);frontier=next;}
const actual=maSignals(ma.rows,'q','ctx',3,30,ma.index);
const scores=new Map(projectCoupled(p,mass).map(x=>[x.ref,x.score]));
for(const r of actual)assert.ok(Math.abs((scores.get(r.id)||0)-r.P)<1e-12);
assert.ok(!JSON.stringify(p).includes('synthetic alpha'));
configureMACues(null);
console.log('coupling packet: IDF, directed weights, unknowns, immutable index, no text and exact MA_P parity passed');
